import pytest

from reglens_ingest.parse.numbering import (
    list_label,
    parse_heading_label,
    parse_label,
    parse_structural,
    to_roman,
)


@pytest.mark.parametrize(
    ("text", "kind", "label", "style"),
    [
        ("5.2.1 The RE shall", "decimal", "5.2.1", "paren"),
        ("5.2.1. The RE shall", "decimal", "5.2.1", "paren"),
        ("18. REs may undertake V-CIP", "decimal", "18", "paren"),
        ("33A. For opening an account", "decimal", "33A", "paren"),
        ("38A.1 Inserted sub-paragraph", "decimal", "38A.1", "paren"),
        ("(a) The provisions", "alpha", "a", "paren"),
        ("(iv) letter of allotment", "roman", "iv", "paren"),
        ("(B) Something", "upper", "B", "paren"),
        ("(3) third", "num", "3", "paren"),
        ("iii. 'Authentication'", "roman", "iii", "dot"),
        ("a. Where the customer", "alpha", "a", "dot"),
        ("i) CDD in case of new customer", "roman", "i", "close"),
        ("xi “Group” - The term", "roman", "xi", "dot"),
    ],
)
def test_parse_label(text: str, kind: str, label: str, style: str) -> None:
    got = parse_label(text)
    assert got is not None
    assert (got.kind, got.label, got.style) == (kind, label, style)


@pytest.mark.parametrize(
    "text",
    [
        "100 per cent of the capital",  # bare number without "." is not a label
        "2016 was the year",
        "i.e. the customer",  # no space after "i."
        "A. K. Sharma signed",  # upper-dot only counts in headings
        "Provided that this rule",
    ],
)
def test_not_a_label(text: str) -> None:
    assert parse_label(text) is None


def test_upper_dot_only_in_headings() -> None:
    got = parse_heading_label("A. Information requirements for wire transfers")
    assert got is not None and (got.kind, got.label) == ("upper", "A")


@pytest.mark.parametrize(
    ("text", "display", "prefix"),
    [
        ("CHAPTER I PRELIMINARY", "Chapter I: PRELIMINARY", "Chapter I"),
        ("Chapter VI - Customer Due Diligence", "Chapter VI: Customer Due Diligence", "Chapter VI"),
        (
            "Part II - CDD Measures for Sole Proprietary firms",
            "Part II: CDD Measures for Sole Proprietary firms",
            "Part II",
        ),  # fmt: skip
        ("Annex I", "Annex I", "Annex I"),
        ("Appendix", "Annex", "Annex"),
    ],
)
def test_structural_headings(text: str, display: str, prefix: str) -> None:
    s = parse_structural(text)
    assert s is not None and s.display == display and s.prefix == prefix


def test_part_of_running_text_is_not_a_heading() -> None:
    assert parse_structural("Part of the customer's documents shall be retained") is None


def test_list_labels() -> None:
    assert list_label("a", 1) == ("alpha", "a")
    assert list_label("a", 27) == ("alpha", "aa")
    assert list_label("i", 14) == ("roman", "xiv")
    assert list_label("A", 2) == ("upper", "B")
    assert list_label(None, 3) == ("num", "3")
    assert [to_roman(n) for n in (4, 9, 19, 40)] == ["iv", "ix", "xix", "xl"]
