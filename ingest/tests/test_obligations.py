"""Obligation extraction: what counts, who is bound, and what the LLM may change."""

import json
import uuid
from collections.abc import Iterator
from datetime import date

import pytest
from sqlalchemy import delete, select
from sqlalchemy.orm import Session, sessionmaker

from reglens_core.answering.providers import ScriptedProvider
from reglens_core.db.models import Document, Obligation, Paragraph
from reglens_core.obligations import ObligationReviewError, applies_clause, approve, edit, reject
from reglens_ingest.obligations import extract
from reglens_ingest.obligations.llm import figures, refine
from reglens_ingest.obligations.rules import find, sentences

# --- rules -------------------------------------------------------------------------------


def test_plain_obligation_binds_regulated_entities() -> None:
    f = find("REs shall preserve the records for at least five years.")
    assert f and not f.skipped
    assert f.actor == "Regulated entities" and f.applies_to == []
    assert "five years" in f.action


def test_passive_voice_binds_the_regulated_entity() -> None:
    f = find("CDD of the proprietor shall be carried out.")
    assert f and f.actor == "Regulated entities"


def test_sector_actor_scopes_applies_to() -> None:
    f = find("Banks shall obtain a self-attested photograph from the customer.")
    assert f and f.actor == "Banks" and f.applies_to == ["bank"]


def test_object_of_the_sentence_is_not_the_actor() -> None:
    f = find("Aadhaar number given to a bank or to a RE notified under the Act shall be redacted.")
    assert f and f.actor == "Regulated entities" and f.applies_to == []


@pytest.mark.parametrize(
    ("text", "reason"),
    [
        ("“Customer” means a person who is engaged in a financial transaction.", "definition"),
        ("The Central Government shall issue the order.", "government"),
        ("FIU-IND shall forward the list to all REs.", "government"),
    ],
)
def test_definitions_and_government_duties_are_skipped(text: str, reason: str) -> None:
    f = find(text)
    assert f and f.skipped and reason in f.skipped


def test_definitions_chapter_is_skipped() -> None:
    f = find("Banks shall mean all scheduled banks.", "Chapter I > Definitions")
    assert f and f.skipped == "definition"


@pytest.mark.parametrize(
    "text",
    [
        "These Directions shall be called the KYC Directions, 2016.",
        "CDD of all members shall not be required while opening the account.",
        "The provisions of these Directions shall apply to every RE.",
        "This circular is issued for information.",
    ],
)
def test_not_duties(text: str) -> None:
    assert find(text) is None


def test_deadline_is_picked_up() -> None:
    f = find("The RE shall update the KYC within 30 days of the change.")
    assert f and f.deadline_text and f.deadline_text.startswith("within 30 days")
    g = find("Periodic updation shall be carried out at least once in every two years.")
    assert g and g.deadline_text == "at least once in every two years"


def test_sentence_split_keeps_abbreviations() -> None:
    assert len(sentences("Up to Rs. 50,000 i.e. the limit. REs shall check.")) == 2


def test_figures_reads_digits_and_words() -> None:
    assert figures("once in every two years, Rs 50,000 and 30 days") == {
        "once",
        "two",
        "50000",
        "30",
    }


# --- LLM pass -----------------------------------------------------------------------------

PARA = (
    "REs shall carry out periodic updation at least once in every two years "
    "for high-risk customers."
)


def _reply(**item: object) -> str:
    base = {
        "id": 1,
        "is_obligation": True,
        "actor": "REs",
        "action": "Update KYC of high-risk customers at least once in every two years",
        "deadline": "",
        "applies_to": [],
        "evidence": PARA,
    }
    return json.dumps([{**base, **item}])  # a bare list, as Gemini often answers


def test_llm_rewrite_is_used_when_it_quotes_and_keeps_numbers() -> None:
    found = find(PARA)
    assert found
    out, problems = refine([(1, PARA, found)], ScriptedProvider([_reply()]))
    assert problems == []
    better, evidence = out[1]
    assert better.action.startswith("Update KYC") and better.actor == "Regulated entities"
    assert evidence == PARA


@pytest.mark.parametrize(
    ("change", "problem"),
    [
        ({"evidence": "REs must do something else entirely, says the model."}, "evidence"),
        ({"action": "Update KYC of high-risk customers periodically"}, "lost"),
        ({"applies_to": ["casino"]}, "applies_to"),
    ],
)
def test_llm_rewrite_is_dropped_when_checks_fail(change: dict[str, object], problem: str) -> None:
    found = find(PARA)
    assert found
    out, problems = refine([(1, PARA, found)], ScriptedProvider([_reply(**change)]))
    assert out == {} and problem in problems[0]


def test_llm_garbage_keeps_rule_wording() -> None:
    found = find(PARA)
    assert found
    out, problems = refine([(1, PARA, found)], ScriptedProvider(["sorry, I can't"]))
    assert out == {} and "JSON" in problems[0]


# --- pipeline and review queue --------------------------------------------------------------


@pytest.fixture
def doc(session_factory: sessionmaker[Session]) -> Iterator[int]:
    with session_factory.begin() as s:
        d = Document(
            title="Master Direction - KYC",
            doc_type="master_direction",
            url=f"https://www.rbi.org.in/x/{uuid.uuid4().hex}",
            topics=["kyc"],
        )
        s.add(d)
        s.flush()
        texts = [
            ("1", "These Directions shall be called the KYC Directions."),
            ("23(a)", "The bank shall obtain a self-attested photograph from the customer."),
            ("38", PARA),
            ("51", "The Central Government shall issue the order."),
        ]
        for i, (no, text) in enumerate(texts):
            s.add(
                Paragraph(
                    document_id=d.id,
                    para_no=no,
                    position=i,
                    effective_from=date(2016, 2, 25),
                    text=text,
                )
            )
        s.flush()
        doc_id = d.id
    yield doc_id
    with session_factory.begin() as s:
        s.execute(delete(Document).where(Document.id == doc_id))


def test_extract_queues_for_review_once(session_factory: sessionmaker[Session], doc: int) -> None:
    st = extract(session_factory, [doc])
    assert st.queued == 2 and st.skipped == {"binds a government body or other regulator": 1}
    with session_factory() as s:
        obs = s.scalars(select(Obligation).order_by(Obligation.id)).all()
        assert {o.status for o in obs} == {"pending_review"}
        assert [o.actor for o in obs] == ["Banks", "Regulated entities"]
    again = extract(session_factory, [doc])
    assert again.queued == 0 and again.already_done == 4 - 2


def test_review_decisions_survive_redo(session_factory: sessionmaker[Session], doc: int) -> None:
    extract(session_factory, [doc])
    with session_factory() as s:
        bank, regs = s.scalars(select(Obligation).order_by(Obligation.id)).all()
    approve(session_factory, bank.id)
    with pytest.raises(ObligationReviewError):
        reject(session_factory, regs.id, " ")
    with pytest.raises(ObligationReviewError):
        edit(session_factory, regs.id, applies_to=["casino"])
    edit(session_factory, regs.id, action="Update KYC every two years", deadline_text="2 years")

    st = extract(session_factory, [doc], redo=True)
    assert st.queued == 1  # the unreviewed one is rebuilt; the approved one stays
    with session_factory() as s:
        assert s.get_one(Obligation, bank.id).status == "approved"


def test_applies_clause_filters_by_business_type(
    session_factory: sessionmaker[Session], doc: int
) -> None:
    extract(session_factory, [doc])
    with session_factory() as s:
        ids = s.scalars(select(Obligation.id)).all()
    for i in ids:
        approve(session_factory, i)
    with session_factory() as s:

        def actors(types: list[str]) -> list[str]:
            q = select(Obligation.actor).where(applies_clause(types)).order_by(Obligation.id)
            return list(s.scalars(q))

        assert actors([]) == ["Banks", "Regulated entities"]
        assert actors(["bank"]) == ["Banks", "Regulated entities"]
        assert actors(["payment_aggregator"]) == ["Regulated entities"]


def test_non_bank_entity_is_not_a_bank() -> None:
    f = find("A non-bank entity shall seek authorisation for operating as a PA.")
    assert f and f.actor == "Regulated entities" and f.applies_to == []
    g = find("A non bank PPI issuer shall maintain an escrow account.")
    assert g and g.actor != "Banks"


def test_commencement_line_is_not_a_duty() -> None:
    assert find("These Directions shall be effective immediately.") is None
