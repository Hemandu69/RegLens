"""Constraints that protect the hard rules: versioning, vocabularies, embedding provenance."""

import uuid
from collections.abc import Iterator
from datetime import date

import pytest
from sqlalchemy import Engine, select, text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from reglens_core.db.models import EMBEDDING_DIM, Chunk, Document, Paragraph


@pytest.fixture
def session(engine: Engine) -> Iterator[Session]:
    """A session whose work is always rolled back."""
    with engine.connect() as conn:
        trans = conn.begin()
        s = Session(bind=conn, join_transaction_mode="create_savepoint")
        yield s
        s.close()
        trans.rollback()


def _doc(**kw: object) -> Document:
    defaults: dict[str, object] = {
        "title": "Master Direction - KYC",
        "doc_type": "master_direction",
        "url": f"https://rbi.org.in/example/{uuid.uuid4().hex}",
        "topics": ["kyc"],
        "applies_to": ["bank"],
    }
    return Document(**(defaults | kw))


def _para(doc: Document, **kw: object) -> Paragraph:
    defaults: dict[str, object] = {
        "para_no": "38.1",
        "text": "Regulated entities shall ...",
        "position": 1,
        "effective_from": date(2016, 2, 25),
    }
    return Paragraph(document_id=doc.id, **(defaults | kw))


def test_only_one_current_version_per_paragraph(session: Session) -> None:
    doc = _doc()
    session.add(doc)
    session.flush()
    session.add(_para(doc))
    session.flush()

    with (
        pytest.raises(IntegrityError, match="uq_paragraphs_one_current_version"),
        session.begin_nested(),
    ):
        session.add(_para(doc, effective_from=date(2023, 5, 4), text="Amended text"))
        session.flush()


def test_amendment_closes_old_version_and_links_new(session: Session) -> None:
    doc = _doc()
    session.add(doc)
    session.flush()
    v1 = _para(doc)
    session.add(v1)
    session.flush()

    v1.effective_to = date(2023, 5, 4)
    v2 = _para(doc, effective_from=date(2023, 5, 4), text="Amended text")
    session.add(v2)
    session.flush()
    v1.superseded_by_id = v2.id
    session.flush()

    as_of = date(2020, 1, 1)
    rows = session.scalars(
        select(Paragraph.text).where(
            Paragraph.document_id == doc.id,
            Paragraph.effective_from <= as_of,
            (Paragraph.effective_to.is_(None)) | (Paragraph.effective_to > as_of),
        )
    ).all()
    assert rows == ["Regulated entities shall ..."]


def test_effective_range_must_be_positive(session: Session) -> None:
    doc = _doc()
    session.add(doc)
    session.flush()
    with pytest.raises(IntegrityError, match="ck_paragraphs_effective_range"):
        session.add(_para(doc, effective_from=date(2024, 1, 1), effective_to=date(2024, 1, 1)))
        session.flush()


@pytest.mark.parametrize(
    ("field", "value", "constraint"),
    [
        ("applies_to", ["crypto_exchange"], "ck_documents_applies_to_valid"),
        ("topics", ["insurance"], "ck_documents_topics_valid"),
        ("doc_type", "blog_post", "ck_documents_doc_type_valid"),
    ],
)
def test_document_vocabularies_are_enforced(
    session: Session, field: str, value: object, constraint: str
) -> None:
    with pytest.raises(IntegrityError, match=constraint):
        session.add(_doc(**{field: value}))
        session.flush()


def test_chunk_fulltext_and_vector_search(session: Session) -> None:
    doc = _doc()
    session.add(doc)
    session.flush()
    para = _para(doc)
    session.add(para)
    session.flush()

    near = [1.0] + [0.0] * (EMBEDDING_DIM - 1)
    far = [0.0] * (EMBEDDING_DIM - 1) + [1.0]
    session.add_all(
        [
            Chunk(
                paragraph_id=para.id,
                chunk_index=0,
                heading_path="Chapter VI > 18",
                text="Video based Customer Identification Process (V-CIP) is permitted.",
                embedding=near,
                embedding_model_version="bge-small-en-v1.5",
            ),
            Chunk(
                paragraph_id=para.id,
                chunk_index=1,
                text="Periodic updation of KYC.",
                embedding=far,
                embedding_model_version="bge-small-en-v1.5",
            ),
        ]
    )
    session.flush()

    fts = session.scalars(
        select(Chunk.chunk_index).where(
            Chunk.tsv.op("@@")(text("websearch_to_tsquery('english', 'customer identification')"))
        )
    ).all()
    assert fts == [0]

    nearest = session.scalars(
        select(Chunk.chunk_index).order_by(Chunk.embedding.cosine_distance(near)).limit(1)
    ).one()
    assert nearest == 0


def test_embedding_requires_model_version(session: Session) -> None:
    doc = _doc()
    session.add(doc)
    session.flush()
    para = _para(doc)
    session.add(para)
    session.flush()
    with pytest.raises(IntegrityError, match="ck_chunks_embedding_versioned"):
        session.add(Chunk(paragraph_id=para.id, text="x", embedding=[0.1] * EMBEDDING_DIM))
        session.flush()
