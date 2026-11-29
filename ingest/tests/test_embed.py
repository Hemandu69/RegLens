import uuid
from collections.abc import Iterator
from datetime import date

import pytest
from sqlalchemy import delete, select, text
from sqlalchemy.orm import Session, sessionmaker

from reglens_core.db.models import Chunk, Document, Paragraph
from reglens_core.retrieval import HashEmbedder
from reglens_core.retrieval.chunking import index_version
from reglens_ingest.embed import embed_pending


class OtherModel(HashEmbedder):
    version = "hash-bow-v2"


@pytest.fixture
def factory(session_factory: sessionmaker[Session]) -> Iterator[sessionmaker[Session]]:
    with session_factory.begin() as s:
        d = Document(
            title="KYC",
            doc_type="master_direction",
            url=f"https://www.rbi.org.in/x/{uuid.uuid4().hex}",
            topics=["kyc"],
        )
        s.add(d)
        s.flush()
        for i, (no, body) in enumerate(
            [
                (
                    "23",
                    "Banks shall open a Small Account, which entails the following limitations:",
                ),
                (
                    "23(iii)",
                    "the balance at any point of time does not exceed rupees fifty thousand.",
                ),
                ("46(b)", "preserve identification records for at least five years. " * 70),
            ]
        ):
            s.add(
                Paragraph(
                    document_id=d.id,
                    para_no=no,
                    text=body,
                    position=i,
                    effective_from=date(2016, 2, 25),
                    heading_path="Chapter VI",
                )
            )
    yield session_factory
    with session_factory.begin() as s:
        s.execute(delete(Document))
        s.execute(text("REFRESH MATERIALIZED VIEW chunk_lexemes"))


def test_embeds_with_parent_context_and_is_rerunnable(factory: sessionmaker[Session]) -> None:
    first = embed_pending(factory, HashEmbedder())
    again = embed_pending(factory, HashEmbedder())
    assert first.chunks_created >= 4  # 46(b) is long and splits
    assert first.chunks_embedded == first.chunks_created
    assert (again.chunks_created, again.chunks_embedded) == (0, 0)

    with factory() as s:
        clause = s.execute(
            select(Chunk.context, Chunk.heading_path, Chunk.embedding_model_version)
            .join(Paragraph)
            .where(Paragraph.para_no == "23(iii)")
        ).one()
        lexemes = s.scalar(text("SELECT count(*) FROM chunk_lexemes"))
    assert clause.context.startswith("Banks shall open a Small Account")
    assert clause.heading_path == "Chapter VI > 23(iii)"
    assert clause.embedding_model_version == index_version(HashEmbedder.version)
    assert lexemes and lexemes > 5  # stats refreshed for BM25


def test_model_change_re_embeds_everything(factory: sessionmaker[Session]) -> None:
    first = embed_pending(factory, HashEmbedder())
    switched = embed_pending(factory, OtherModel())
    assert switched.chunks_created == 0
    assert switched.chunks_embedded == first.chunks_embedded
    rebuilt = embed_pending(factory, OtherModel(), rebuild=True)
    assert rebuilt.chunks_created == first.chunks_created
