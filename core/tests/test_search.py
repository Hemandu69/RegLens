"""Hybrid retrieval against the test database, with deterministic fake models."""

import uuid
from collections.abc import Iterator
from datetime import date

import pytest
from sqlalchemy import delete, text
from sqlalchemy.orm import Session, sessionmaker

from reglens_core.db.models import Chunk, Document, Paragraph
from reglens_core.retrieval import (
    Filters,
    HashEmbedder,
    WordOverlapReranker,
    retrieve,
    rrf,
)
from reglens_core.retrieval.chunking import embedding_input, index_version
from reglens_core.retrieval.search import fulltext_search

EMB = HashEmbedder()


@pytest.fixture
def factory(session_factory: sessionmaker[Session]) -> Iterator[sessionmaker[Session]]:
    yield session_factory
    with session_factory.begin() as s:
        s.execute(delete(Document))
        s.execute(text("REFRESH MATERIALIZED VIEW chunk_lexemes"))


def _add(
    s: Session,
    doc: Document,
    para_no: str,
    body: str,
    eff_from: date = date(2016, 1, 1),
    eff_to: date | None = None,
    version: str | None = None,
) -> Paragraph:
    p = Paragraph(
        document_id=doc.id,
        para_no=para_no,
        text=body,
        position=0,
        effective_from=eff_from,
        effective_to=eff_to,
        heading_path="Chapter I",
    )
    s.add(p)
    s.flush()
    vec = EMB.embed_documents([embedding_input(f"Chapter I > {para_no}", body)])[0]
    s.add(
        Chunk(
            paragraph_id=p.id,
            heading_path=f"Chapter I > {para_no}",
            text=body,
            embedding=vec,
            embedding_model_version=version or index_version(EMB.version),
        )
    )
    return p


def _doc(s: Session, **kw: object) -> Document:
    fields: dict[str, object] = {
        "title": "KYC Directions",
        "doc_type": "master_direction",
        "url": f"https://www.rbi.org.in/x/{uuid.uuid4().hex}",
        "topics": ["kyc"],
    }
    d = Document(**(fields | kw))
    s.add(d)
    s.flush()
    return d


def _refresh(s: Session) -> None:
    s.execute(text("REFRESH MATERIALIZED VIEW chunk_lexemes"))


def test_rrf_rewards_agreement() -> None:
    scores = rrf([[1, 2, 3], [3, 4, 1]])
    assert max(scores, key=scores.get) in (1, 3)  # type: ignore[arg-type]
    assert scores[1] > scores[2] and scores[3] > scores[4]


def test_bm25_rare_terms_beat_common_words(factory: sessionmaker[Session]) -> None:
    with factory.begin() as s:
        d = _doc(s)
        filler = "the customer account of the bank customer account bank customer " * 8
        _add(s, d, "10", filler + "records")
        target_id = _add(
            s, d, "56", "The CKYCR receives and stores KYC records of the customer."
        ).id
        for i in range(8):
            _add(s, d, f"{20 + i}", f"Every bank customer account must follow rule {i}.")
        _refresh(s)
    with factory() as s:
        ids = fulltext_search(s, "What does CKYCR do with customer account records?", Filters(), 5)
        top = s.get_one(Chunk, ids[0])
    assert top.paragraph_id == target_id


def test_as_of_date_selects_the_version_in_force(factory: sessionmaker[Session]) -> None:
    with factory.begin() as s:
        d = _doc(s)
        _add(
            s,
            d,
            "38",
            "Periodic updation every ten years for low risk customers.",
            eff_to=date(2023, 5, 4),
        )
        _add(
            s,
            d,
            "38",
            "Periodic updation every eight years for low risk customers.",
            eff_from=date(2023, 5, 4),
        )
        _refresh(s)
    q = "periodic updation low risk customers"
    with factory() as s:
        now = retrieve(s, q, EMB, filters=Filters(as_of=date(2026, 1, 1)))
        then = retrieve(s, q, EMB, filters=Filters(as_of=date(2020, 1, 1)))
    assert [h.text for h in now.hits] == [
        "Periodic updation every eight years for low risk customers."
    ]
    assert [h.text for h in then.hits] == [
        "Periodic updation every ten years for low risk customers."
    ]
    assert then.hits[0].has_newer_version and not now.hits[0].has_newer_version


def test_business_type_topic_and_withdrawn_filters(factory: sessionmaker[Session]) -> None:
    with factory.begin() as s:
        bank_only = _doc(s, applies_to=["bank"])
        unclassified = _doc(s)
        ppi = _doc(s, applies_to=["ppi_issuer"], topics=["ppi"])
        withdrawn = _doc(s, withdrawn_on=date(2024, 1, 1))
        for d, n in ((bank_only, "1"), (unclassified, "2"), (ppi, "3"), (withdrawn, "4")):
            _add(s, d, n, f"Wallet issuers shall complete full KYC within the limit {n}.")
        _refresh(s)
    q = "wallet issuers full KYC"
    with factory() as s:
        for_ppi = retrieve(s, q, EMB, filters=Filters(business_type="ppi_issuer"))
        kyc_topic = retrieve(s, q, EMB, filters=Filters(topics=("kyc",)))
    assert sorted(h.para_no for h in for_ppi.hits) == ["2", "3"]  # unclassified kept
    assert "3" not in {h.para_no for h in kyc_topic.hits}
    assert "4" not in {h.para_no for h in for_ppi.hits}  # withdrawn before today


def test_vectors_from_another_model_version_are_ignored(factory: sessionmaker[Session]) -> None:
    with factory.begin() as s:
        d = _doc(s)
        _add(s, d, "1", "Video based customer identification process.", version="old-model|v1")
        _refresh(s)
    with factory() as s:
        res = retrieve(s, "video based customer identification", EMB, mode="vector")
    assert res.hits == []


def test_hybrid_rerank_and_paragraph_dedupe(factory: sessionmaker[Session]) -> None:
    with factory.begin() as s:
        d = _doc(s)
        p = _add(s, d, "18", "V-CIP infrastructure must be housed in the RE's own premises.")
        vec = EMB.embed_documents(["V-CIP infrastructure second chunk of the same paragraph"])[0]
        s.add(
            Chunk(
                paragraph_id=p.id,
                chunk_index=1,
                heading_path="Chapter I > 18",
                text="V-CIP infrastructure second chunk of the same paragraph",
                embedding=vec,
                embedding_model_version=index_version(EMB.version),
            )
        )
        _add(s, d, "19", "Small accounts have a balance limit of fifty thousand rupees.")
        _refresh(s)
    with factory() as s:
        res = retrieve(
            s, "Where must V-CIP infrastructure be housed?", EMB, WordOverlapReranker(), top_k=5
        )
    assert res.mode == "hybrid+rerank"
    assert [h.para_no for h in res.hits][:1] == ["18"]
    assert len([h for h in res.hits if h.para_no == "18"]) == 1  # two chunks, one citation
    assert res.hits[0].rerank_score is not None
    assert {"embed_query", "vector", "fulltext", "rerank"} <= set(res.timings_ms)


def test_amending_circular_folded_into_a_direction_is_not_searched(
    factory: sessionmaker[Session],
) -> None:
    from reglens_core.db.models import Amendment

    with factory.begin() as s:
        md = _doc(s)
        _add(s, md, "38", "Periodic updation of KYC at least once in every two years.")
        circ = _doc(s, title="Amendment to the KYC Direction", doc_type="notification")
        _add(s, circ, "2", "In paragraph 38 periodic updation of KYC shall be substituted.")
        other = _doc(s, title="Standalone KYC circular", doc_type="circular")
        _add(s, other, "1", "Periodic updation of KYC for dormant accounts.")
        rejected = _doc(s, title="Wrongly linked circular", doc_type="circular")
        _add(s, rejected, "1", "Periodic updation of KYC for wallets.")
        for src, status in ((circ, "approved"), (rejected, "rejected")):
            s.add(
                Amendment(
                    origin="footnote", source_document_id=src.id, target_document_id=md.id,
                    target_para_no="38", action="substitute", status=status,
                    extracted_by="rule", fingerprint=uuid.uuid4().hex,
                )
            )  # fmt: skip
        _refresh(s)
    with factory() as s:
        hits = retrieve(s, "periodic updation of KYC", EMB, mode="hybrid", top_k=10).hits
    titles = {h.document_title for h in hits}
    assert "Amendment to the KYC Direction" not in titles  # folded into the direction
    assert {"KYC Directions", "Standalone KYC circular", "Wrongly linked circular"} <= titles


def test_same_wording_in_two_directions_is_one_hit(factory: sessionmaker[Session]) -> None:
    """Entity-wise directions repeat paragraphs word for word: cite the wording once."""
    text = "Regulated entities shall keep customer identification records for five years."
    with factory.begin() as s:
        banks, nbfcs = _doc(s, applies_to=["bank"]), _doc(s, applies_to=["digital_lender"])
        _add(s, banks, "9", text)
        _add(s, nbfcs, "11", text.upper().replace(".", ";"))  # same words, other punctuation
        _add(s, nbfcs, "12", "Regulated entities shall keep transaction records for five years.")
        _refresh(s)
    q = "how long are customer identification records kept"
    with factory() as s:
        anyone = retrieve(s, q, EMB, top_k=5)
        nbfc = retrieve(s, q, EMB, top_k=5, filters=Filters(business_type="digital_lender"))
    assert sorted(h.para_no for h in anyone.hits) == ["12", "9"] or sorted(
        h.para_no for h in anyone.hits
    ) == ["11", "12"]
    assert sorted(h.para_no for h in nbfc.hits) == ["11", "12"]  # its own copy when narrowed


def test_siblings_give_the_model_the_clause_with_the_number(factory: sessionmaker[Session]) -> None:
    from reglens_core.retrieval.search import with_siblings

    with factory.begin() as s:
        d = _doc(s)
        _add(s, d, "6", "The policy shall include measures of natural justice:")
        _add(s, d, "6(1)", "Issue a detailed Show Cause Notice (SCN) to the person.")
        _add(s, d, "6(2)", "Give not less than 21 days to respond to the said SCN.")
        _add(s, d, "6(3)", "Pass a reasoned order on the SCN.")
        _add(s, d, "7", "Report frauds to the RBI within 14 days.")
        _refresh(s)
    with factory() as s:
        found = retrieve(s, "issue a show cause notice", EMB, top_k=1)
        assert [h.para_no for h in found.hits] == ["6(1)"]
        extra = with_siblings(s, found.hits, date.today(), index_version(EMB.version))
    assert [h.para_no for h in extra] == ["6(2)", "6(3)"]  # nearest siblings, not 6 or 7
    with factory() as s:
        assert with_siblings(s, found.hits, date(2000, 1, 1), index_version(EMB.version)) == []


def test_an_older_chunk_format_of_the_same_model_still_searches(
    factory: sessionmaker[Session],
) -> None:
    """While the daily job rebuilds chunks in a new format, semantic search keeps working."""
    with factory.begin() as s:
        d = _doc(s)
        _add(
            s,
            d,
            "1",
            "Video based customer identification process.",
            version=f"{EMB.version}|chunks-v1",
        )
        _add(
            s,
            d,
            "2",
            "Video based customer identification process.",
            version="other-model|chunks-v3",
        )
        _refresh(s)
    with factory() as s:
        res = retrieve(s, "video based customer identification", EMB, mode="vector")
    assert [h.para_no for h in res.hits] == ["1"]  # same model: yes; another model: never
