from datetime import date

import pytest
from rbi_fakes import DETAILS, FEED

from reglens_ingest.classify import guess_doc_type, guess_topics
from reglens_ingest.detail import parse_detail
from reglens_ingest.rss import canonical_detail_url, parse_rss


def test_parse_rss_handles_bom_and_canonicalises_links() -> None:
    items = parse_rss(FEED)
    assert [i.rbi_id for i in items] == [900, 901]
    assert all(
        i.url.startswith("https://www.rbi.org.in/Scripts/NotificationUser.aspx?Id=") for i in items
    )
    assert items[0].published_at is not None
    assert items[0].published_at.utcoffset().total_seconds() == 5.5 * 3600  # IST


@pytest.mark.parametrize(
    "link",
    [
        "http://www.rbi.org.in/scripts/NotificationUser.aspx?Id=13768&Mode=0",
        "https://www.rbi.org.in/Scripts/NotificationUser.aspx?id=13768",
        " https://rbi.org.in/scripts/notificationuser.aspx?Id=13768&Mode=0 ",
    ],
)
def test_same_notification_always_has_one_url(link: str) -> None:
    url, rbi_id = canonical_detail_url(link)
    assert rbi_id == 13768
    assert url == "https://www.rbi.org.in/Scripts/NotificationUser.aspx?Id=13768&Mode=0"


def test_parse_pdf_only_detail_page() -> None:
    d = parse_detail(DETAILS["900"], "https://www.rbi.org.in/Scripts/NotificationUser.aspx")
    assert d.title and "Know Your Customer" in d.title
    assert d.pdf_url == "https://rbidocs.rbi.org.in/rdocs/notification/PDFs/NOTI900.PDF"
    assert d.pdf_size == "241 kb"
    assert d.body_text is None and d.ref_no is None


def test_parse_detail_page_with_body() -> None:
    d = parse_detail(DETAILS["901"], "https://www.rbi.org.in/Scripts/NotificationUser.aspx")
    assert d.ref_no == "RBI/2026-27/88"
    assert d.issued_on == date(2026, 11, 26)


def test_unrecognised_page_returns_empty_detail() -> None:
    d = parse_detail(b"<html><body>maintenance</body></html>", "https://www.rbi.org.in/")
    assert d.title is None and d.pdf_url is None


@pytest.mark.parametrize(
    ("text", "topics"),
    [
        ("Master Direction - Know Your Customer (KYC) Direction, 2016", ["kyc"]),
        ("Guidelines on Digital Lending: Default Loss Guarantee", ["digital_lending"]),
        ("Regulation of Payment Aggregators - Cross Border", ["payment_aggregators"]),
        ("Master Directions on Prepaid Payment Instruments (PPIs)", ["ppi"]),
        ("Interest Rate on Deposits", []),
        ("Happiness index for rappIs", []),  # case-sensitive PPI acronym, no false positive
    ],
)
def test_guess_topics(text: str, topics: list[str]) -> None:
    assert guess_topics(text) == topics


@pytest.mark.parametrize(
    ("title", "doc_type"),
    [
        # Amendment directions change a direction; they aren't one (matters for targets).
        (
            "Reserve Bank of India (Payment Banks - KYC) Amendment Directions, 2026",
            "notification",
        ),
        ("Amendment to the Master Direction (MD) on KYC", "notification"),
        ("Reserve Bank of India (Commercial Banks - KYC) Directions, 2025", "master_direction"),
        ("Master Direction - Know Your Customer (KYC) Direction, 2016", "master_direction"),
        ("Master Circular - Loans and Advances", "master_circular"),
        ("Interest Rate on Deposits", "notification"),
    ],
)
def test_guess_doc_type(title: str, doc_type: str) -> None:
    assert guess_doc_type(title) == doc_type
