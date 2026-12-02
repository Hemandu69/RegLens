"""Policy gap check: duties found from RBI's own wording, scored against a pasted policy."""

import uuid
from collections.abc import Iterator
from datetime import date

import pytest
from sqlalchemy import delete
from sqlalchemy.orm import Session, sessionmaker

from reglens_core import gapcheck
from reglens_core.db.models import Document, Paragraph
from reglens_core.retrieval import HashEmbedder

TEXTS = {
    "4": "Definitions used in these directions are set out below.",
    "5": "The NBFC shall keep records of every transaction for at least five years.",
    "6": "The NBFC shall carry out the following before onboarding a customer:",
    "6(1)": "verify the customer's identity using an officially valid document;",
    "7": "This chapter describes the background to the framework in general terms.",
}


@pytest.fixture
def doc(session_factory: sessionmaker[Session]) -> Iterator[int]:
    with session_factory.begin() as s:
        d = Document(title="NBFC KYC Directions", doc_type="master_direction",
                     url=f"https://example.test/{uuid.uuid4().hex}", topics=["kyc"],
                     applies_to=["digital_lender"])  # fmt: skip
        s.add(d)
        s.flush()
        for i, (no, text) in enumerate(TEXTS.items()):
            heading = (
                "Chapter I: Definitions" if no == "4" else "Chapter II: Customer due diligence"
            )
            s.add(Paragraph(document_id=d.id, para_no=no, text=text, position=i,
                            heading_path=heading, effective_from=date(2025, 11, 28)))  # fmt: skip
        doc_id = d.id
    yield doc_id
    with session_factory.begin() as s:
        s.execute(delete(Document).where(Document.id == doc_id))


def test_requirements_are_duties_and_their_list_items(
    doc: int, session_factory: sessionmaker[Session]
) -> None:
    with session_factory() as s:
        reqs = gapcheck.requirements(s, "kyc", "digital_lender", date.today())
        mine = [r.para_no for r in reqs if r.document_id == doc]
        assert mine == ["5", "6", "6(1)"]  # not definitions, not background prose
        assert not [r for r in gapcheck.requirements(s, "kyc", "bank", date.today())
                    if r.document_id == doc]  # fmt: skip
        assert not [r for r in gapcheck.requirements(s, "kyc", None, date(2025, 1, 1))
                    if r.document_id == doc]  # not in force yet  # fmt: skip


def test_scores_a_policy_and_never_keeps_it(
    doc: int, session_factory: sessionmaker[Session]
) -> None:
    policy = (
        "Our records policy.\n"
        "The NBFC shall keep records of every transaction for at least five years.\n"
        "Unrelated: the office canteen opens at nine and closes at five every weekday."
    )
    with session_factory() as s:
        report = gapcheck.check(s, HashEmbedder(), policy, "kyc", "digital_lender", date.today())
    mine = {f.requirement.para_no: f for f in report.findings if f.requirement.document_id == doc}
    assert mine["5"].status == "covered" and mine["5"].score > 0.99
    assert "five years" in (mine["5"].passage or "")
    assert mine["6(1)"].status == "missing" and mine["6(1)"].passage is None
    assert report.passages == 2  # "Our records policy." is too short to count


def test_passages_cut_long_text_into_windows() -> None:
    long = " ".join(f"word{i}" for i in range(200))
    parts = gapcheck.passages(long + "\n\nshort line\n" + "x " * 10)
    assert len(parts) >= 4 and all(len(p.split()) <= 60 for p in parts)
    assert "short line" not in parts  # under six words
