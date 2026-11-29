"""Daily import: RSS feed -> detail pages -> documents (+ PDFs when the site allows it).

Safe to re-run: documents are deduped by canonical URL and files by sha256. Every run is
logged in `jobs` with counts, so the health dashboard can show the last successful import.

RBI's PDF host serves a bot challenge to automated clients (checked 28 Nov 2026). We try
one PDF per run; if it is blocked we stop trying for the rest of the run and those
documents wait for a manual browser download into data/raw/inbox/ (see inbox.py).
"""

import logging
from dataclasses import asdict, dataclass, field
from datetime import UTC, datetime
from pathlib import Path

from sqlalchemy import select
from sqlalchemy.orm import Session, sessionmaker

from reglens_core.db.models import Document, Job
from reglens_core.db.vocab import JobStatus
from reglens_ingest.classify import guess_doc_type, guess_topics
from reglens_ingest.detail import parse_detail
from reglens_ingest.http import BlockedError, PoliteClient
from reglens_ingest.rss import NOTIFICATIONS_FEED, FeedItem, canonical_detail_url, parse_rss
from reglens_ingest.storage import relative_to_data, store_pdf

log = logging.getLogger(__name__)

JOB_TYPE = "ingest_feeds"


@dataclass
class ImportStats:
    seen: int = 0
    new: int = 0
    already_known: int = 0
    pdf_downloaded: int = 0
    pdf_needs_manual: int = 0
    pdf_duplicate: int = 0
    failed: int = 0
    pdf_blocked: bool = False
    errors: list[str] = field(default_factory=list)


@dataclass
class Importer:
    session_factory: sessionmaker[Session]
    client: PoliteClient
    data_dir: Path
    download_pdfs: bool = True
    stats: ImportStats = field(default_factory=ImportStats)

    @property
    def raw_dir(self) -> Path:
        return self.data_dir / "raw"

    def import_item(self, item: FeedItem) -> None:
        self.stats.seen += 1
        with self.session_factory.begin() as s:
            if s.scalar(select(Document.id).where(Document.url == item.url)) is not None:
                self.stats.already_known += 1
                return

        page = self.client.get(item.url)
        detail = parse_detail(page.content, item.url)
        title = detail.title or item.title

        with self.session_factory.begin() as s:
            doc = Document(
                title=title,
                doc_type=guess_doc_type(title),
                ref_no=detail.ref_no,
                issued_on=detail.issued_on or (item.published_at and item.published_at.date()),
                url=item.url,
                file_url=detail.pdf_url,
                topics=guess_topics(title, detail.body_text),
            )
            s.add(doc)
            s.flush()
            if detail.pdf_url:
                self._attach_pdf(s, doc, detail.pdf_url)
        self.stats.new += 1

    def _attach_pdf(self, s: Session, doc: Document, pdf_url: str) -> None:
        if not self.download_pdfs or self.stats.pdf_blocked:
            self.stats.pdf_needs_manual += 1
            return
        try:
            res = self.client.get(pdf_url, use_cache=False, expect_pdf=True)
        except BlockedError as exc:
            log.warning("PDF host blocked automated download; stopping PDF fetches: %s", exc)
            self.stats.pdf_blocked = True
            self.stats.pdf_needs_manual += 1
            return

        digest, path = store_pdf(self.raw_dir, res.content)
        if s.scalar(select(Document.id).where(Document.file_hash == digest)) is not None:
            self.stats.pdf_duplicate += 1  # same file already attached to another document
            return
        doc.file_hash = digest
        doc.file_path = relative_to_data(path, self.data_dir)
        doc.mime_type = "application/pdf"
        self.stats.pdf_downloaded += 1

    def run(self, items: list[FeedItem]) -> ImportStats:
        for item in items:
            try:
                self.import_item(item)
            except Exception as exc:  # noqa: BLE001 - one bad item must not stop the run
                self.stats.failed += 1
                self.stats.errors.append(f"{item.url}: {exc.__class__.__name__}: {exc}")
                log.exception("failed to import %s", item.url)
        return self.stats


def _start_job(factory: sessionmaker[Session], payload: dict[str, object]) -> int:
    with factory.begin() as s:
        job = Job(
            job_type=JOB_TYPE,
            status=JobStatus.RUNNING.value,
            payload=payload,
            started_at=datetime.now(UTC),
            attempts=1,
        )
        s.add(job)
        s.flush()
        return job.id


def _finish_job(
    factory: sessionmaker[Session], job_id: int, stats: ImportStats, error: str | None
) -> None:
    with factory.begin() as s:
        job = s.get_one(Job, job_id)
        failed = error is not None or (stats.failed > 0 and stats.new == 0 and stats.seen > 0)
        job.status = (JobStatus.FAILED if failed else JobStatus.SUCCEEDED).value
        job.result = asdict(stats)
        job.error = error or ("; ".join(stats.errors[:5]) or None)
        job.finished_at = datetime.now(UTC)


def import_feeds(
    factory: sessionmaker[Session],
    client: PoliteClient,
    data_dir: Path,
    feed_urls: list[str] | None = None,
    download_pdfs: bool = True,
) -> ImportStats:
    feeds = feed_urls or [NOTIFICATIONS_FEED]
    job_id = _start_job(factory, {"feeds": feeds, "download_pdfs": download_pdfs})
    importer = Importer(factory, client, data_dir, download_pdfs)
    error = None
    try:
        for feed in feeds:
            res = client.get(feed, use_cache=False)  # feeds change; always fetch fresh
            importer.run(parse_rss(res.content))
    except Exception as exc:  # noqa: BLE001 - recorded on the job, then re-raised
        error = f"{exc.__class__.__name__}: {exc}"
        raise
    finally:
        _finish_job(factory, job_id, importer.stats, error)
    return importer.stats


def import_urls(
    factory: sessionmaker[Session],
    client: PoliteClient,
    data_dir: Path,
    urls: list[str],
    download_pdfs: bool = True,
) -> ImportStats:
    """Import specific detail pages, e.g. the hand-collected MVP documents (backfill)."""
    items = []
    for raw in urls:
        url, rbi_id = canonical_detail_url(raw)
        items.append(FeedItem(title="", url=url, rbi_id=rbi_id, published_at=None))
    job_id = _start_job(factory, {"urls": [i.url for i in items], "download_pdfs": download_pdfs})
    importer = Importer(factory, client, data_dir, download_pdfs)
    try:
        importer.run(items)
    finally:
        _finish_job(factory, job_id, importer.stats, None)
    return importer.stats
