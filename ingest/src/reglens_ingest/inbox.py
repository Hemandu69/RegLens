"""Attach PDFs you downloaded by hand (browser) to their documents.

Save PDFs into data/raw/inbox/ with the filename RBI gives them (e.g. NOTI3160...F30.PDF).
Browser duplicates like "NOTI...F30 (1).PDF" are fine. For a document without a known PDF
link, name the file doc-<document id>.pdf.
"""

import re
import shutil
from dataclasses import dataclass, field
from pathlib import Path, PurePosixPath
from urllib.parse import urlsplit

from sqlalchemy import func, select
from sqlalchemy.orm import Session, sessionmaker

from reglens_core.db.in_force import document_in_force
from reglens_core.db.models import Document, Paragraph
from reglens_ingest.hashing import sha256_file
from reglens_ingest.storage import relative_to_data

BROWSER_COPY_SUFFIX = re.compile(r"\s*\(\d+\)$")
DOC_ID_NAME = re.compile(r"^doc-(\d+)$", re.I)


@dataclass
class InboxStats:
    attached: list[str] = field(default_factory=list)
    duplicates: list[str] = field(default_factory=list)
    unmatched: list[str] = field(default_factory=list)
    not_pdf: list[str] = field(default_factory=list)


def _clean_stem(path: Path) -> str:
    return BROWSER_COPY_SUFFIX.sub("", path.stem)


def _find_document(s: Session, path: Path) -> Document | None:
    stem = _clean_stem(path)
    if m := DOC_ID_NAME.match(stem):
        return s.get(Document, int(m.group(1)))
    wanted = f"{stem}.pdf".lower()
    candidates = s.scalars(select(Document).where(Document.file_url.is_not(None))).all()
    for doc in candidates:
        name = PurePosixPath(urlsplit(doc.file_url or "").path).name.lower()
        if name == wanted:
            return doc
    return None


def import_inbox(factory: sessionmaker[Session], data_dir: Path) -> InboxStats:
    inbox = data_dir / "raw" / "inbox"
    stats = InboxStats()
    if not inbox.exists():
        return stats

    for path in sorted(p for p in inbox.iterdir() if p.is_file()):
        with path.open("rb") as f:
            if f.read(5) != b"%PDF-":
                stats.not_pdf.append(path.name)  # e.g. a saved bot-challenge page
                continue

        digest = sha256_file(path)
        with factory.begin() as s:
            if s.scalar(select(func.count()).where(Document.file_hash == digest)):
                dup_dir = inbox / "duplicates"
                dup_dir.mkdir(exist_ok=True)
                shutil.move(path, dup_dir / path.name)
                stats.duplicates.append(path.name)
                continue

            doc = _find_document(s, path)
            if doc is None or doc.file_hash is not None:
                stats.unmatched.append(path.name)
                continue

            target = data_dir / "raw" / "pdf" / f"{digest}.pdf"
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.move(path, target)
            doc.file_hash = digest
            doc.file_path = relative_to_data(target, data_dir)
            doc.mime_type = "application/pdf"
            stats.attached.append(f"{path.name} -> document {doc.id}")
    return stats


def documents_needing_files(
    factory: sessionmaker[Session], mvp_only: bool = True
) -> list[Document]:
    with factory() as s:
        has_text = select(Paragraph.id).where(Paragraph.document_id == Document.id).exists()
        q = select(Document).where(
            Document.file_url.is_not(None),
            Document.file_path.is_(None),
            document_in_force(),
            ~has_text,
        )
        if mvp_only:
            q = q.where(func.cardinality(Document.topics) > 0)
        return list(s.scalars(q.order_by(Document.issued_on.desc().nulls_last())).all())
