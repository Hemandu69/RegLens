"""Find amendment links and put them in the review queue. Nothing is applied here.

    footnote_links(doc)      consolidated direction -> one link per amendment footnote
    backfill_sources(doc)    import the circulars those footnotes name (polite fetches)
    circular_links(doc)      an amending circular's own text -> rules (+ LLM fallback)

Every link is saved with a fingerprint, so re-running never duplicates the queue.
"""

import hashlib
import re
from dataclasses import dataclass, field
from datetime import date, datetime
from pathlib import Path

from sqlalchemy import func, select, update
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session, sessionmaker

from reglens_core.answering.providers import LLMProvider
from reglens_core.db.models import Amendment, Document, Paragraph
from reglens_core.db.vocab import AmendmentOrigin, DocumentType, ExtractedBy
from reglens_ingest.amendments.footnotes import parse_footnote
from reglens_ingest.amendments.llm import extract_with_llm
from reglens_ingest.amendments.rules import Candidate, extract, needs_llm
from reglens_ingest.detail import parse_detail
from reglens_ingest.http import PoliteClient
from reglens_ingest.importer import import_urls
from reglens_ingest.rss import canonical_detail_url


@dataclass
class LinkStats:
    found: int = 0
    new: int = 0
    already_queued: int = 0
    unparsed: list[str] = field(default_factory=list)
    problems: list[str] = field(default_factory=list)


def fingerprint(*parts: object) -> str:
    return hashlib.sha256("\x1f".join(str(p) for p in parts).encode()).hexdigest()


def _save(s: Session, values: dict[str, object]) -> bool:
    """True if queued now, False if this fingerprint was already queued. Uses RETURNING:
    rowcount is -1 for INSERT ... ON CONFLICT DO NOTHING with this driver."""
    stmt = (
        insert(Amendment)
        .values(**values)
        .on_conflict_do_nothing(index_elements=["fingerprint"])
        .returning(Amendment.id)
    )
    return s.execute(stmt).scalar() is not None


def _doc_id_for_url(s: Session, url: str | None) -> int | None:
    if not url:
        return None
    canonical, _ = canonical_detail_url(url)
    return s.scalar(select(Document.id).where(Document.url == canonical))


# --------------------------------------------------------------------------- footnotes


def footnote_links(factory: sessionmaker[Session], document_id: int) -> LinkStats:
    stats = LinkStats()
    with factory.begin() as s:
        doc = s.get_one(Document, document_id)
        paras = s.scalars(
            select(Paragraph).where(
                Paragraph.document_id == document_id,
                func.jsonb_array_length(Paragraph.footnotes) > 0,
            )
        ).all()
        for p in paras:
            for fn in p.footnotes:
                link = parse_footnote(fn.get("text", ""), fn.get("links", []), fn.get("date"))
                if link is None:
                    stats.unparsed.append(f"{p.para_no}: {fn.get('text', '')[:80]}")
                    continue
                stats.found += 1
                source_url = canonical_detail_url(link.source_url)[0] if link.source_url else None
                created = _save(
                    s,
                    {
                        "origin": AmendmentOrigin.FOOTNOTE.value,
                        "source_document_id": _doc_id_for_url(s, source_url),
                        "source_ref_text": link.source_ref_text,
                        "source_url": source_url,
                        "target_document_id": doc.id,
                        "target_ref_text": doc.ref_no or doc.title,
                        "target_para_no": p.para_no,
                        "target_paragraph_id": p.id,
                        "action": link.action,
                        "old_text": link.old_text,
                        "evidence_text": fn.get("text"),
                        "effective_from": link.effective_from,
                        "extracted_by": ExtractedBy.RULE.value,
                        "confidence": 0.95,
                        "fingerprint": fingerprint(
                            "footnote", doc.url, p.para_no, fn.get("marker"), fn.get("text")
                        ),
                    },
                )
                stats.new += created
                stats.already_queued += not created
    return stats


def backfill_sources(
    factory: sessionmaker[Session], client: PoliteClient, data_dir: Path, document_id: int
) -> tuple[int, int]:
    """Import the amending circulars that footnotes link to; returns (imported, linked)."""
    with factory() as s:
        urls = sorted(
            set(
                s.scalars(
                    select(Amendment.source_url).where(
                        Amendment.target_document_id == document_id,
                        Amendment.source_url.is_not(None),
                        Amendment.source_document_id.is_(None),
                    )
                ).all()
            )
        )
    stats = import_urls(factory, client, data_dir, urls, download_pdfs=False) if urls else None
    linked = 0
    with factory.begin() as s:
        for url in urls:
            doc_id = s.scalar(select(Document.id).where(Document.url == url))
            if doc_id:
                linked += s.execute(
                    update(Amendment)
                    .where(Amendment.source_url == url, Amendment.source_document_id.is_(None))
                    .values(source_document_id=doc_id)
                ).rowcount
    return (stats.new if stats else 0), linked


# --------------------------------------------------------------------------- circular text

_TARGET_DOC = re.compile(
    r"(?P<title>(?:Master Direction|Master Circular|Directions?)[^.;\n]{0,120}?)\s+dated\s+"
    r"(?P<date>(?:January|February|March|April|May|June|July|August|September|October|"
    r"November|December)\s+\d{1,2},\s+\d{4})",
    re.I,
)


_TARGET_TITLE = re.compile(
    r"(?P<title>[^.;\n]{0,120}?\bDirections?,?\s+(?P<year>(?:19|20)\d{2}))", re.I
)


def _by_title(s: Session, text: str, exclude_id: int) -> tuple[int | None, str | None]:
    """'Reserve Bank of India (Know Your Customer (KYC)) Directions, 2016' -> the master
    direction with the most similar title from that year (pg_trgm), if clearly similar."""
    for m in _TARGET_TITLE.finditer(text):
        phrase = " ".join(m.group("title").split())
        if re.search(r"amendment", phrase, re.I):
            continue  # the circular naming itself
        row = s.execute(
            select(Document.id, func.similarity(Document.title, phrase).label("sim"))
            .where(
                Document.id != exclude_id,
                Document.doc_type == DocumentType.MASTER_DIRECTION.value,
                Document.title.contains(m.group("year")),
            )
            .order_by(func.similarity(Document.title, phrase).desc())
            .limit(1)
        ).first()
        if row and row.sim >= 0.3:
            return row.id, phrase
    return None, None


def resolve_target_document(
    s: Session, text: str, exclude_id: int
) -> tuple[int | None, str | None]:
    """'Master Direction (MD) on KYC dated February 25, 2016' -> the document issued that
    day. Only master directions/circulars are considered: they're what circulars amend."""
    for m in _TARGET_DOC.finditer(text):
        try:
            when = datetime.strptime(" ".join(m.group("date").split()), "%B %d, %Y").date()
        except ValueError:
            continue
        ids = s.scalars(
            select(Document.id).where(
                Document.issued_on == when,
                Document.id != exclude_id,
                Document.doc_type.in_(
                    [DocumentType.MASTER_DIRECTION.value, DocumentType.MASTER_CIRCULAR.value]
                ),
            )
        ).all()
        if len(ids) == 1:
            return ids[0], " ".join(m.group(0).split())
    return _by_title(s, text, exclude_id)


def circular_text(doc: Document, client: PoliteClient | None, s: Session) -> str:
    if client is not None:
        detail = parse_detail(client.get(doc.url).content, doc.url)
        if detail.body_text:
            return detail.body_text
    rows = s.scalars(
        select(Paragraph.text)
        .where(Paragraph.document_id == doc.id, Paragraph.effective_to.is_(None))
        .order_by(Paragraph.position)
    ).all()
    return "\n".join(rows)


def circular_links(
    factory: sessionmaker[Session],
    document_id: int,
    client: PoliteClient | None,
    provider: LLMProvider | None = None,
) -> LinkStats:
    stats = LinkStats()
    with factory() as s:
        doc = s.get_one(Document, document_id)
        text = circular_text(doc, client, s)
        target_id, target_ref = resolve_target_document(s, text, doc.id)
        issued_on: date | None = doc.issued_on
        url = doc.url
    if not text:
        stats.problems.append("no text: download/parse the circular first")
        return stats
    candidates: list[tuple[Candidate, str]] = [
        (c, ExtractedBy.RULE.value) for c in extract(text, issued_on)
    ]
    if needs_llm(text, [c for c, _ in candidates]) and provider is not None:
        llm_found, problems = extract_with_llm(text, issued_on, provider)
        candidates += [(c, ExtractedBy.LLM.value) for c in llm_found]
        stats.problems += problems
    if target_id is None and candidates:
        stats.problems.append("couldn't tell which document this circular amends: set it in review")
    with factory.begin() as s:
        for c, how in candidates:
            stats.found += 1
            current = None
            if target_id is not None:
                current = s.scalar(
                    select(Paragraph.id).where(
                        Paragraph.document_id == target_id,
                        Paragraph.para_no == c.target_para_no,
                        Paragraph.effective_to.is_(None),
                    )
                )
            created = _save(
                s,
                {
                    "origin": AmendmentOrigin.CIRCULAR.value,
                    "source_document_id": document_id,
                    "source_url": url,
                    "target_document_id": target_id,
                    "target_ref_text": target_ref,
                    "target_para_no": c.target_para_no,
                    "target_paragraph_id": current,
                    "action": c.action,
                    "new_text": c.new_text,
                    "evidence_text": c.evidence,
                    "effective_from": c.effective_from,
                    "extracted_by": how,
                    "confidence": c.confidence if target_id else min(c.confidence, 0.5),
                    "fingerprint": fingerprint("circular", url, c.target_para_no, c.action),
                },
            )
            stats.new += created
            stats.already_queued += not created
    return stats
