"""Obligation extraction: rules find them, an optional LLM shortens them, people approve them."""

import hashlib
import logging
from dataclasses import asdict, dataclass, field
from datetime import UTC, datetime

from sqlalchemy import delete, exists, select, true
from sqlalchemy.orm import Session, sessionmaker

from reglens_core.answering.providers import LLMProvider
from reglens_core.db.in_force import document_in_force
from reglens_core.db.models import Document, Job, Obligation, Paragraph
from reglens_core.db.vocab import DocumentType, ExtractedBy, JobStatus, ReviewStatus
from reglens_ingest.obligations.llm import BATCH, refine
from reglens_ingest.obligations.rules import Found, find

log = logging.getLogger(__name__)
JOB_TYPE = "extract_obligations"
CONSOLIDATED = (DocumentType.MASTER_DIRECTION.value, DocumentType.MASTER_CIRCULAR.value)


@dataclass
class ExtractStats:
    paragraphs: int = 0
    queued: int = 0
    by_llm: int = 0
    already_done: int = 0
    skipped: dict[str, int] = field(default_factory=dict)
    problems: list[str] = field(default_factory=list)


def fingerprint(paragraph_id: int) -> str:
    # One extracted obligation per paragraph version. A manual one gets its own fingerprint.
    return hashlib.sha256(f"obligation:{paragraph_id}".encode()).hexdigest()[:32]


def extract(
    factory: sessionmaker[Session],
    document_ids: list[int],
    provider: LLMProvider | None = None,
    redo: bool = False,
    consolidated_only: bool = True,
) -> ExtractStats:
    """Queue obligations from the current paragraphs of these documents. Paragraphs that
    already have an obligation (pending, approved or rejected) are left alone, so a
    reviewer's decision is never re-proposed.

    By default only consolidated texts (master directions and master circulars) are read.
    An amending circular's duties end up in the consolidated text once its amendment is
    approved, so reading the circular as well would queue duplicates, some already out of
    date ("paragraph 10(f) is amended to read as follows: ...")."""
    st = ExtractStats()
    if redo:
        # Throw away only what nobody has reviewed yet; decisions stay.
        with factory.begin() as s:
            s.execute(
                delete(Obligation).where(
                    Obligation.status == ReviewStatus.PENDING_REVIEW.value,
                    Obligation.extracted_by != ExtractedBy.MANUAL.value,
                    Obligation.paragraph_id.in_(
                        select(Paragraph.id).where(Paragraph.document_id.in_(document_ids))
                    ),
                )
            )
    with factory() as s:
        done = exists().where(Obligation.paragraph_id == Paragraph.id)
        rows = s.execute(
            select(Paragraph.id, Paragraph.text, Paragraph.heading_path, done)
            .join(Document, Document.id == Paragraph.document_id)
            .where(
                Paragraph.document_id.in_(document_ids),
                Paragraph.effective_to.is_(None),
                Paragraph.is_table.is_(False),
                document_in_force(),
                Document.doc_type.in_(CONSOLIDATED) if consolidated_only else true(),
            )
            .order_by(Paragraph.document_id, Paragraph.position)
        ).all()

    todo: list[tuple[int, str, Found]] = []
    for pid, text, heading, already in rows:
        st.paragraphs += 1
        if already:
            st.already_done += 1
            continue
        found = find(text, heading)
        if found is None:
            continue
        if found.skipped:
            st.skipped[found.skipped] = st.skipped.get(found.skipped, 0) + 1
            continue
        todo.append((pid, text, found))

    refined: dict[int, tuple[Found, str]] = {}
    if provider is not None:
        for i in range(0, len(todo), BATCH):
            got, problems = refine(todo[i : i + BATCH], provider)
            refined.update(got)
            st.problems.extend(problems)
            if any(p.startswith("LLM unavailable") for p in problems):
                st.problems.append("stopped the LLM pass; the rest keep the rule wording")
                break

    with factory.begin() as s:
        for pid, _text, found in todo:
            evidence = found.action
            by = ExtractedBy.RULE.value
            if pid in refined:
                better, quoted = refined[pid]
                if better.skipped:
                    st.skipped[better.skipped] = st.skipped.get(better.skipped, 0) + 1
                    continue
                found, evidence, by = better, quoted, ExtractedBy.LLM.value
                st.by_llm += 1
            s.add(
                Obligation(
                    paragraph_id=pid,
                    actor=found.actor[:200],
                    action=found.action,
                    deadline_text=found.deadline_text,
                    applies_to=found.applies_to,
                    evidence=evidence[:2000],
                    fingerprint=fingerprint(pid),
                    extracted_by=by,
                )
            )
            st.queued += 1
        now = datetime.now(UTC)
        s.add(
            Job(
                job_type=JOB_TYPE,
                status=JobStatus.SUCCEEDED.value,
                payload={"documents": document_ids, "llm": provider is not None},
                result={k: v for k, v in asdict(st).items() if k != "problems"},
                started_at=now,
                finished_at=now,
                attempts=1,
            )
        )
    return st
