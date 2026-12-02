"""Build chunks for parsed paragraphs and embed them.

Re-runnable:
- paragraphs without chunks get chunks;
- chunks without a vector, or with a vector from a different index version (model, model
  revision or chunk format), get (re-)embedded;
- the lexeme statistics used for IDF in full-text ranking are refreshed at the end.
Re-parsing a document deletes its paragraphs, and the chunks go with them (ON DELETE CASCADE),
so they are rebuilt on the next run. `rebuild=True` drops every chunk first (use it after a
CHUNK_FORMAT change, since chunk text/context are built here).
"""

import time
from dataclasses import asdict, dataclass
from datetime import UTC, datetime

from sqlalchemy import delete, or_, select, text
from sqlalchemy.orm import Session, sessionmaker

from reglens_core.db.models import Chunk, Job, Paragraph
from reglens_core.db.vocab import JobStatus
from reglens_core.retrieval.acronyms import expansions, find_definitions, rare
from reglens_core.retrieval.chunking import (
    CHUNK_FORMAT,
    chunk_heading,
    chunk_paragraph,
    embedding_input,
    index_version,
    parent_context,
    parent_para_no,
)
from reglens_core.retrieval.models import Embedder

JOB_TYPE = "embed_chunks"


@dataclass
class EmbedStats:
    chunks_created: int = 0
    chunks_embedded: int = 0
    index_version: str = ""
    seconds: float = 0.0


def build_chunks(factory: sessionmaker[Session]) -> int:
    created = 0
    with factory.begin() as s:
        missing = ~select(Chunk.id).where(Chunk.paragraph_id == Paragraph.id).exists()
        paras = s.scalars(select(Paragraph).where(missing)).all()
        if not paras:
            return 0
        doc_ids = {p.document_id for p in paras}
        # Parent text, from the version in force at the same time as the child.
        lookup: dict[tuple[int, str], list[Paragraph]] = {}
        texts: dict[int, list[str]] = {}
        for p in s.scalars(select(Paragraph).where(Paragraph.document_id.in_(doc_ids))):
            lookup.setdefault((p.document_id, p.para_no), []).append(p)
            texts.setdefault(p.document_id, []).append(p.text)
        abbreviations = {d: rare(find_definitions(t), t) for d, t in texts.items()}

        for p in paras:
            parent_no = parent_para_no(p.para_no)
            parent = None
            if parent_no:
                versions = lookup.get((p.document_id, parent_no), [])
                parent = next(
                    (v for v in versions if v.effective_from <= p.effective_from
                     and (v.effective_to is None or v.effective_to > p.effective_from)),
                    versions[-1] if versions else None,
                )  # fmt: skip
            heading = chunk_heading(p.heading_path, p.para_no)
            parent_ctx = parent_context(parent.text if parent else None)
            for c in chunk_paragraph(p.text, p.is_table):
                spelled = expansions(c.text, abbreviations[p.document_id])
                context = "\n".join(x for x in (parent_ctx, spelled) if x) or None
                s.add(Chunk(paragraph_id=p.id, chunk_index=c.index, heading_path=heading,
                            text=c.text, context=context))  # fmt: skip
                created += 1
    return created


def refresh_lexeme_stats(factory: sessionmaker[Session]) -> None:
    with factory.begin() as s:
        s.execute(text("REFRESH MATERIALIZED VIEW chunk_lexemes"))


def embed_pending(
    factory: sessionmaker[Session],
    embedder: Embedder,
    batch_size: int = 64,
    rebuild: bool = False,
) -> EmbedStats:
    t0 = time.perf_counter()
    if rebuild:
        with factory.begin() as s:
            s.execute(delete(Chunk))
    version = index_version(embedder.version)
    with factory.begin() as s:
        # Chunks built under an older chunk format have older context text: rebuild them
        # (re-embedding alone would keep the old context).
        s.execute(
            delete(Chunk).where(
                Chunk.embedding_model_version.is_not(None),
                ~Chunk.embedding_model_version.endswith(f"|chunks-{CHUNK_FORMAT}"),
            )
        )
    stats = EmbedStats(chunks_created=build_chunks(factory), index_version=version)
    while True:
        with factory.begin() as s:
            batch = s.scalars(
                select(Chunk)
                .where(or_(Chunk.embedding.is_(None), Chunk.embedding_model_version != version))
                .order_by(Chunk.id)
                .limit(batch_size)
            ).all()
            if not batch:
                break
            vectors = embedder.embed_documents(
                [embedding_input(c.heading_path or "", c.text, c.context) for c in batch]
            )
            for chunk, vec in zip(batch, vectors, strict=True):
                chunk.embedding = vec
                chunk.embedding_model_version = version
            stats.chunks_embedded += len(batch)
    refresh_lexeme_stats(factory)
    stats.seconds = round(time.perf_counter() - t0, 1)
    with factory.begin() as s:
        now = datetime.now(UTC)
        s.add(Job(job_type=JOB_TYPE, status=JobStatus.SUCCEEDED.value, result=asdict(stats),
                  started_at=now, finished_at=now, attempts=1))  # fmt: skip
    return stats
