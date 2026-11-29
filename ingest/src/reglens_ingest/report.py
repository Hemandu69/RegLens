"""Markdown dump of a parsed document, for hand-checking against the official page."""

from sqlalchemy import select
from sqlalchemy.orm import Session, sessionmaker

from reglens_core.db.models import Document, Paragraph


def paragraphs_markdown(factory: sessionmaker[Session], document_id: int) -> str:
    with factory() as s:
        doc = s.get_one(Document, document_id)
        paras = s.scalars(
            select(Paragraph)
            .where(Paragraph.document_id == document_id, Paragraph.effective_to.is_(None))
            .order_by(Paragraph.position)
        ).all()
        lines = [
            f"# {doc.title}",
            "",
            f"Source: {doc.url}  ",
            f"Parser version {doc.parser_version}, {len(paras)} current paragraphs.",
            "",
            "Check each against the official page: number, heading path, text start, tables.",
            "",
        ]
        for p in paras:
            kind = " (table)" if p.is_table else ""
            lines.append(f"## `{p.para_no}`{kind} - page {p.page or '-'}")
            lines.append(f"*{p.heading_path or '(no heading)'}*  ")
            lines.append(f"effective from {p.effective_from}")
            lines.append("")
            lines.append(p.text if len(p.text) < 600 else p.text[:600] + " …")
            for f in p.footnotes:
                lines.append(f"> fn {f['marker']}: {f['text']}")
            lines.append("")
        return "\n".join(lines)
