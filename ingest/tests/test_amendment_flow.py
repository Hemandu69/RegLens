"""Queue -> review -> versions, against the test database."""

import json
import uuid
from collections.abc import Iterator
from datetime import date

import pytest
from sqlalchemy import delete, select
from sqlalchemy.orm import Session, sessionmaker

from reglens_core.amendments import ReviewError, approve, edit, history_gaps, pending, reject
from reglens_core.answering import ScriptedProvider
from reglens_core.db.models import Amendment, Document, Paragraph
from reglens_ingest.amendments.llm import extract_with_llm
from reglens_ingest.amendments.pipeline import circular_links, footnote_links

KYC_URL = f"https://www.rbi.org.in/Scripts/BS_ViewMasDirections.aspx?id={uuid.uuid4().hex[:6]}"


@pytest.fixture
def factory(session_factory: sessionmaker[Session]) -> Iterator[sessionmaker[Session]]:
    with session_factory.begin() as s:
        md = Document(
            title="Master Direction - KYC Direction, 2016",
            doc_type="master_direction",
            url=KYC_URL,
            issued_on=date(2016, 2, 25),
            topics=["kyc"],
            ref_no="RBI/DBR/2015-16/18",
        )
        s.add(md)
        s.flush()
        rows = [
            (
                "2(a)",
                "The provisions apply to every RE.",
                date(2023, 10, 17),
                [
                    {
                        "marker": "3",
                        "text": "Amended vide circular DOR.AML.REC.44 dated October 17, 2023.",
                        "links": [
                            "https://www.rbi.org.in/Scripts/NotificationUser.aspx?Id=12549&Mode=0"
                        ],
                        "date": "2023-10-17",
                    }
                ],
            ),
            (
                "38(c)",
                "Deleted.",
                date(2018, 4, 20),
                [
                    {
                        "marker": "9",
                        "text": "Deleted vide amendment dated April 20, 2018. Deleted portion "
                        "read as: “Low risk customers may complete verification within "
                        "six months.”",
                        "links": [],
                        "date": "2018-04-20",
                    }
                ],
            ),
            ("41", "REs shall have systems for PEPs.", date(2016, 2, 25), []),
        ]
        for i, (no, text, start, notes) in enumerate(rows):
            s.add(
                Paragraph(
                    document_id=md.id,
                    para_no=no,
                    text=text,
                    position=i,
                    effective_from=start,
                    footnotes=notes,
                )
            )
    yield session_factory
    with session_factory.begin() as s:
        s.execute(delete(Amendment))
        s.execute(delete(Document))


def _md_id(factory: sessionmaker[Session]) -> int:
    with factory() as s:
        return s.scalar(select(Document.id).where(Document.url == KYC_URL))  # type: ignore[return-value]


def _versions(factory: sessionmaker[Session], para_no: str) -> list[tuple[str, date, date | None]]:
    with factory() as s:
        rows = s.execute(
            select(Paragraph.text, Paragraph.effective_from, Paragraph.effective_to)
            .where(Paragraph.para_no == para_no)
            .order_by(Paragraph.effective_from)
        )
        return [tuple(r) for r in rows]  # type: ignore[misc]


def test_footnote_links_are_queued_once(factory: sessionmaker[Session]) -> None:
    md = _md_id(factory)
    first = footnote_links(factory, md)
    again = footnote_links(factory, md)
    assert (first.found, first.new) == (2, 2)
    assert (again.new, again.already_queued) == (0, 2)
    assert {(a.target_para_no, a.action) for a in pending(factory, md)} == {
        ("2(a)", "amend"),
        ("38(c)", "delete"),
    }


def test_approving_a_footnote_with_old_text_rebuilds_the_earlier_version(
    factory: sessionmaker[Session],
) -> None:
    md = _md_id(factory)
    footnote_links(factory, md)
    deleted = next(a for a in pending(factory, md) if a.target_para_no == "38(c)")
    result = approve(factory, deleted.id)
    assert "earlier version rebuilt" in result.outcome
    assert _versions(factory, "38(c)") == [
        (
            "Low risk customers may complete verification within six months",
            date(2016, 2, 25),
            date(2018, 4, 20),
        ),
        ("Deleted.", date(2018, 4, 20), None),
    ]


def test_footnote_without_old_text_is_link_only_and_flags_a_history_gap(
    factory: sessionmaker[Session],
) -> None:
    md = _md_id(factory)
    footnote_links(factory, md)
    amended = next(a for a in pending(factory, md) if a.target_para_no == "2(a)")
    assert "link only" in approve(factory, amended.id).outcome
    with factory() as s:
        pid = s.scalar(select(Paragraph.id).where(Paragraph.para_no == "2(a)"))
        assert [p.para_no for p in history_gaps(s, [pid], date(2022, 1, 1))] == ["2(a)"]
        assert history_gaps(s, [pid], date(2024, 1, 1)) == []  # in force by then: no gap


def test_circular_substitute_closes_old_version_and_adds_new(
    factory: sessionmaker[Session],
) -> None:
    md = _md_id(factory)
    with factory.begin() as s:
        circ = Document(
            title="Amendment to the Master Direction on KYC",
            doc_type="notification",
            url=f"https://www.rbi.org.in/x/{uuid.uuid4().hex}",
            issued_on=date(2024, 1, 4),
        )
        s.add(circ)
        s.flush()
        s.add(
            Paragraph(
                document_id=circ.id,
                para_no="2",
                position=0,
                effective_from=date(2024, 1, 4),
                text="Please refer to the Master Direction (MD) on KYC dated February 25, "
                "2016. Section 41 of the Master Direction is substituted as under: "
                "“REs shall identify PEPs and apply enhanced due diligence.”",
            )
        )
        circ_id = circ.id
    stats = circular_links(factory, circ_id, client=None)
    assert stats.new == 1 and not stats.problems
    (a,) = [x for x in pending(factory, md) if x.target_para_no == "41"]
    assert a.target_document_id == md and a.action == "substitute"
    approve(factory, a.id)
    assert _versions(factory, "41") == [
        ("REs shall have systems for PEPs.", date(2016, 2, 25), date(2024, 1, 4)),
        ("REs shall identify PEPs and apply enhanced due diligence.", date(2024, 1, 4), None),
    ]
    with pytest.raises(ReviewError, match="already approved"):
        approve(factory, a.id)


def test_amend_without_text_needs_an_edit_first_and_reject_works(
    factory: sessionmaker[Session],
) -> None:
    md = _md_id(factory)
    with factory.begin() as s:
        s.add(
            Amendment(
                origin="manual",
                source_ref_text="test circular",
                target_document_id=md,
                target_para_no="41",
                action="amend",
                effective_from=date(2025, 1, 1),
                extracted_by="manual",
                fingerprint="t1",
            )
        )
        s.add(
            Amendment(
                origin="manual",
                source_ref_text="noise",
                target_document_id=md,
                target_para_no="99",
                action="delete",
                extracted_by="manual",
                fingerprint="t2",
            )
        )
    a1, a2 = sorted(pending(factory, md), key=lambda a: a.fingerprint)
    with pytest.raises(ReviewError, match="needs new_text"):
        approve(factory, a1.id)
    edit(factory, a1.id, new_text="REs shall review PEP status yearly.")
    assert "new version from 2025-01-01" in approve(factory, a1.id).outcome
    reject(factory, a2.id, "not a real change")
    with factory() as s:
        assert s.get_one(Amendment, a2.id).status == "rejected"


def test_llm_fallback_drops_links_it_cannot_quote() -> None:
    text = "The clause relating to V-CIP in paragraph 18 stands amended as per the attached Annex."
    reply = json.dumps(
        {
            "amendments": [
                {
                    "target_paragraph": "18",
                    "action": "amend",
                    "new_text": "",
                    "evidence": "The clause relating to V-CIP in paragraph 18 stands amended",
                },
                {
                    "target_paragraph": "19",
                    "action": "delete",
                    "new_text": "",
                    "evidence": "Paragraph 19 is deleted entirely.",
                },  # not in the text: invented
                {
                    "target_paragraph": "Annex IV",
                    "action": "amend",
                    "new_text": "",
                    "evidence": "as per the attached Annex",
                },
            ]
        }
    )
    found, problems = extract_with_llm(text, date(2025, 1, 1), ScriptedProvider([reply]))
    assert [(c.target_para_no, c.action, c.confidence) for c in found] == [("18", "amend", 0.6)]
    assert any("not quoted" in p for p in problems)
    assert any("not a paragraph number" in p for p in problems)
