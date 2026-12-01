"""Parse an RBI notification detail page (NotificationUser.aspx).

Layout (Nov 2026): a `table.tablebg` holds the PDF link (`a#APDF_...`) and size
(`span#SPDF_...`) in the first `td.tableheader`, the title in a bold `td.tableheader`, and the
HTML body (older circulars) in `tr.tablecontent2`. Newer directions are PDF-only, so the body
can be empty.
"""

import re
from dataclasses import dataclass
from datetime import date, datetime
from urllib.parse import urljoin

from bs4 import BeautifulSoup

# RBI/2026-27/88, RBI/DBR/2015-16/18, and mixed-case departments: RBI/DoS/2026-27/463
REF_NO = re.compile(r"RBI/(?:[A-Za-z]+/)*\d{4}-\d{2,4}/\d+")
LONG_DATE = re.compile(
    r"\b(January|February|March|April|May|June|July|August|September|October|November|"
    r"December)\s+(\d{1,2}),\s+(\d{4})\b"
)


@dataclass(frozen=True)
class DetailPage:
    title: str | None
    pdf_url: str | None
    pdf_size: str | None
    body_text: str | None
    ref_no: str | None
    issued_on: date | None


def _first_date(text: str) -> date | None:
    m = LONG_DATE.search(text)
    if not m:
        return None
    try:
        return datetime.strptime(" ".join(m.groups()), "%B %d %Y").date()
    except ValueError:
        return None


def parse_detail(html: bytes, base_url: str) -> DetailPage:
    soup = BeautifulSoup(html, "lxml")
    table = soup.select_one("table.tablebg")
    if table is None:
        return DetailPage(None, None, None, None, None, None)

    pdf = table.select_one("a[id^=APDF_][href]")
    size = table.select_one("span[id^=SPDF_]")
    title_el = table.select_one("td.tableheader b")
    body_el = table.select_one("tr.tablecontent2")

    body = body_el.get_text("\n", strip=True) if body_el else ""
    ref = REF_NO.search(body)
    return DetailPage(
        title=title_el.get_text(" ", strip=True) if title_el else None,
        pdf_url=urljoin(base_url, str(pdf["href"]).strip()) if pdf else None,
        pdf_size=size.get_text(strip=True) if size else None,
        body_text=body or None,
        ref_no=ref.group(0) if ref else None,
        issued_on=_first_date(body) if body else None,
    )
