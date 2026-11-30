"""Parse a stored document and save its paragraphs.

Source choice: the HTML page when it carries the full text (master directions, older
circulars: cleaner, and footnotes record amendments), else the downloaded PDF.

effective_from: RBI's HTML master directions are *consolidated*: the text is the current
wording, with footnotes like "Amended vide circular ... dated October 17, 2023". So a paragraph
is valid from the later of the document's issue date and its latest amendment footnote. This
never presents amended wording as valid before the amendment (hard rule 2: never silently use
superseded text). Older versions come from the amendment chain in step 7.
"""

import logging
from dataclasses import dataclass, field
from datetime import UTC, date, datetime
from pathlib import Path

from sqlalchemy import delete, func, select
from sqlalchemy.orm import Session, sessionmaker

from reglens_core.db.in_force import document_in_force
from reglens_core.db.models import Amendment, Document, Job, Obligation, Paragraph
from reglens_core.db.vocab import JobStatus, ReviewStatus
from reglens_ingest.http import PoliteClient
from reglens_ingest.parse.assemble import ParseOutput, assemble
from reglens_ingest.parse.html_source import body_text_length, html_blocks
from reglens_ingest.parse.pdf_source import pdf_blocks

log = logging.getLogger(__name__)

PARSER_VERSION = "1"
MIN_HTML_BODY_CHARS = 2000  # below this the page is just a title + PDF link
JOB_TYPE = "parse_document"


class ParseRefused(Exception):
    """Re-parsing would orphan reviewed work (obligations, approved amendments)."""


@dataclass
class ParseResult:
    document_id: int
    source: str
    paragraphs: int = 0
    tables: int = 0
    with_footnotes: int = 0
    warnings: list[str] = field(default_factory=list)


def _effective_from(issued_on: date, footnote_dates: list[date]) -> date:
    return max([issued_on, *footnote_dates])


def parse_source(
    doc: Document, client: PoliteClient | None, data_dir: Path
) -> tuple[str, ParseOutput]:
    if client is not None:
        page = client.get(doc.url)  # cached after the import
        if body_text_length(page.content) >= MIN_HTML_BODY_CHARS:
            blocks, notes = html_blocks(page.content)
            return "html", assemble(blocks, notes)
    if doc.file_path:
        blocks, notes, warnings = pdf_blocks(data_dir / doc.file_path)
        out = assemble(blocks, notes)
        out.warnings[:0] = warnings
        return "pdf", out
    raise FileNotFoundError(
        f"document {doc.id} has no full-text HTML and no PDF yet (see `reglens-ingest needs-files`)"
    )


def _guard(s: Session, document_id: int, force: bool) -> None:
    para_ids = select(Paragraph.id).where(Paragraph.document_id == document_id)
    obligations = s.scalar(
        select(func.count()).select_from(Obligation).where(Obligation.paragraph_id.in_(para_ids))
    )
    approved = s.scalar(
        select(func.count())
        .select_from(Amendment)
        .where(
            Amendment.status == ReviewStatus.APPROVED.value,
            (Amendment.source_paragraph_id.in_(para_ids))
            | (Amendment.resulting_paragraph_id.in_(para_ids)),
        )
    )
    if (obligations or approved) and not force:
        raise ParseRefused(
            f"document {document_id}: {obligations} obligation(s) and {approved} approved "
            "amendment(s) point at its paragraphs; pass force=True to re-parse anyway"
        )


def parse_document(
    factory: sessionmaker[Session],
    document_id: int,
    client: PoliteClient | None,
    data_dir: Path,
    force: bool = False,
) -> ParseResult:
    with factory() as s:
        doc = s.get_one(Document, document_id)
        source, out = parse_source(doc, client, data_dir)
        issued_on = doc.issued_on

    result = ParseResult(document_id, source, warnings=list(out.warnings))
    if issued_on is None:
        result.warnings.append("document has no issue date; using today for effective_from")
        issued_on = date.today()

    with factory.begin() as s:
        _guard(s, document_id, force)
        s.execute(delete(Paragraph).where(Paragraph.document_id == document_id))
        for p in out.paragraphs:
            dates = [f.date for f in p.footnotes if f.date]
            s.add(
                Paragraph(
                    document_id=document_id,
                    para_no=p.para_no,
                    heading_path=p.heading_path,
                    text=p.text,
                    is_table=p.is_table,
                    table_data=p.table_data,
                    position=p.position,
                    page=p.page,
                    effective_from=_effective_from(issued_on, dates),
                    footnotes=[f.as_json() for f in p.footnotes],
                )
            )
            result.paragraphs += 1
            result.tables += p.is_table
            result.with_footnotes += bool(p.footnotes)
        doc = s.get_one(Document, document_id)
        doc.parser_version = PARSER_VERSION
        doc.parsed_at = datetime.now(UTC)
        s.add(
            Job(
                job_type=JOB_TYPE,
                status=JobStatus.SUCCEEDED.value,
                payload={"document_id": document_id, "force": force},
                result={
                    "source": source,
                    "paragraphs": result.paragraphs,
                    "tables": result.tables,
                    "warnings": result.warnings[:50],
                    "warning_count": len(result.warnings),
                },
                started_at=datetime.now(UTC),
                finished_at=datetime.now(UTC),
                attempts=1,
            )
        )
    return result


def documents_to_parse(factory: sessionmaker[Session], mvp_only: bool = True) -> list[int]:
    """Documents never parsed, or parsed by an older parser version."""
    with factory() as s:
        q = select(Document.id).where(
            (Document.parser_version.is_(None)) | (Document.parser_version != PARSER_VERSION),
            document_in_force(),
        )
        if mvp_only:
            q = q.where(func.cardinality(Document.topics) > 0)
        return list(s.scalars(q.order_by(Document.id)).all())
