"""Amendment extraction rules, on wording taken from real RBI circulars."""

from datetime import date

import pytest

from reglens_ingest.amendments.footnotes import parse_footnote
from reglens_ingest.amendments.rules import extract, needs_llm

# DOR.AML.REC.66 (4 Jan 2024), shortened
PEP = (
    "2. In the extant Direction, the definition of Politically Exposed Persons (PEPs) is "
    "provided in sub-clause (xvii) of clause (a) of Section 3 of the MD on KYC. However, in "
    "order to provide better clarity, it has been decided to include the definition of PEPs "
    "as an explanation to Section 41 of the Master Direction as under:\n"
    "“Explanation: For the purpose of this Section, PEPs are individuals who are or have "
    "been entrusted with prominent public functions by a foreign country.”\n"
    "3. Consequently, the sub-clause (xvii) of clause (a) of Section 3 of the above quoted "
    "Master Direction has been removed."
)

# 2nd Amendment Directions, 2025 (links in the HTML break sentences across lines)
SECOND_2025 = (
    "4. These Amendment Directions modify the Directions as under:\n"
    "(i) In paragraph 1\n, the following words shall be inserted after sub-para 1(b), namely: -"
    "\n“\n1(c) The Frequently Asked Questions (FAQs) on KYC may be accessed at the "
    "following link\n.\n”.\n"
    "(ii) In paragraph 11\n, after the word “\ndisadvantaged\n”, the following words "
    "shall be inserted, namely: -\n“\nincluding the Persons with Disabilities (PwDs).\n”"
)


def _found(text: str) -> set[tuple[str, str]]:
    return {(c.target_para_no, c.action) for c in extract(text, date(2024, 1, 4))}


def test_real_pep_circular_matches_its_footnotes() -> None:
    cands = extract(PEP, date(2024, 1, 4))
    assert {(c.target_para_no, c.action) for c in cands} == {
        ("41", "insert"),
        ("3(a)(xvii)", "delete"),
    }
    insert = next(c for c in cands if c.action == "insert")
    assert insert.new_text and insert.new_text.startswith("Explanation: For the purpose")
    assert insert.effective_from == date(2024, 1, 4)


def test_new_subpara_numbers_itself_and_word_edits_are_amends() -> None:
    cands = {c.target_para_no: c for c in extract(SECOND_2025, date(2025, 8, 14))}
    assert cands["1(c)"].action == "insert" and cands["1(c)"].new_text.startswith(
        "1(c) The FAQs"[:4]
    )
    assert cands["11"].action == "amend" and cands["11"].new_text is None  # only words change
    assert "1(b)" not in cands  # "after sub-para 1(b)" is the anchor, not the target


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        (
            "(ii) After paragraph 38(a)(ii), the following paragraph 38(a)(iia) shall be "
            "inserted, namely:- “38(a)(iia) New text.”",
            {("38(a)(iia)", "insert")},
        ),
        ("Paragraph 5.2.1 shall be substituted as under: “new”", {("5.2.1", "substitute")}),
        (
            "Paragraph 3 of the Master Direction issued under the PML Act is amended.",
            {("3", "amend")},
        ),
        (
            "in exercise of the powers conferred by sections 35A of the Banking Regulation Act, "
            "1949, sections 45JA, 45K and 45L of the Reserve Bank of India Act are amended.",
            set(),
        ),
        ("Please refer to paragraph 16 of the Master Direction.", set()),  # no change verb
    ],
)
def test_rules(text: str, expected: set[tuple[str, str]]) -> None:
    assert _found(text) == expected


def test_anchor_without_numbered_text_gets_low_confidence() -> None:
    (c,) = extract("(i) A new clause shall be inserted before paragraph 38(a), namely:", None)
    assert (c.target_para_no, c.action, c.confidence) == ("38(a)", "insert", 0.5)


def test_effective_date_from_text() -> None:
    (c,) = extract("Paragraph 7 is deleted with effect from April 1, 2026.", date(2026, 1, 5))
    assert c.effective_from == date(2026, 4, 1)


def test_needs_llm_only_for_unparsed_amendment_text() -> None:
    assert needs_llm("The relevant clause on V-CIP stands amended as per the Annex.", [])
    assert not needs_llm("Please refer to the circular on interest rates.", [])


@pytest.mark.parametrize(
    ("text", "links", "action", "when", "old"),
    [
        (
            "Amended vide circular DOR.AML.REC.44/14.01.001/2023-24 dated October 17, 2023.",
            ["https://www.rbi.org.in/Scripts/NotificationUser.aspx?Id=12549&Mode=0"],
            "amend",
            date(2023, 10, 17),
            None,
        ),
        (
            "Inserted vide circular DOR.AML.REC.66/14.01.001/2023-24 dated January 04, 2024.",
            [],
            "insert",
            date(2024, 1, 4),
            None,
        ),
        (
            "Deleted vide amendment dated April 20, 2018. Deleted portion read as: “REs shall "
            "complete verification within six months.”",
            [],
            "delete",
            date(2018, 4, 20),
            "REs shall complete verification within six months",
        ),
    ],
)
def test_parse_footnote(
    text: str, links: list[str], action: str, when: date, old: str | None
) -> None:
    link = parse_footnote(text, links, None)
    assert link is not None
    assert (link.action, link.effective_from, link.old_text) == (action, when, old)
    assert link.source_url == (links[0] if links else None)


def test_non_amendment_footnote_is_ignored() -> None:
    assert parse_footnote("See also the FAQs on KYC.", [], None) is None
