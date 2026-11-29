"""Amendment links from the footnotes of a consolidated direction.

RBI's HTML master directions are kept up to date in place, and each change carries a
footnote, e.g.

  "Amended vide circular DOR.AML.REC.44/14.01.001/2023-24 dated October 17, 2023."  (+ link)
  "Inserted vide circular DOR.AML.REC.66/... dated January 04, 2024."
  "Deleted vide amendment dated April 20, 2018. Deleted portion read as: '...'"

These are the most reliable links we have: RBI states the target paragraph (the one the
footnote is attached to), the action, the date and the amending circular. Some deleted ones
even give the old wording, which is enough to rebuild the earlier version on approval.
"""

import re
from dataclasses import dataclass
from datetime import date, datetime

VERB = re.compile(r"^(?P<verb>Amended|Inserted|Added|Deleted|Substituted|Omitted|Modified)\b", re.I)
VIA = re.compile(
    r"\bvide\s+(?P<via>.+?)(?:\s+dated\s+(?P<date>[A-Z][a-z]+\s+\d{1,2},\s+\d{4}))", re.S
)
READ_AS = re.compile(
    r"(?:portion|text|paragraph|clause)?\s*read as\s*:?\s*(?P<old>.+)$", re.I | re.S
)

ACTION_FOR_VERB = {
    "amended": "amend",
    "modified": "amend",
    "inserted": "insert",
    "added": "insert",
    "deleted": "delete",
    "omitted": "delete",
    "substituted": "substitute",
}


@dataclass(frozen=True)
class FootnoteLink:
    action: str
    source_ref_text: str  # "circular DOR.AML.REC.44/14.01.001/2023-24 dated October 17, 2023"
    source_url: str | None
    effective_from: date | None
    old_text: str | None


def parse_footnote(text: str, links: list[str], fallback_date: str | None) -> FootnoteLink | None:
    text = " ".join(text.split())
    verb = VERB.match(text)
    if not verb:
        return None
    via = VIA.search(text)
    when = None
    if via and via.group("date"):
        try:
            when = datetime.strptime(via.group("date"), "%B %d, %Y").date()
        except ValueError:
            when = None
    if when is None and fallback_date:
        when = date.fromisoformat(fallback_date)
    old = READ_AS.search(text)
    old_text = old.group("old").strip(" \"“”'.") if old else None
    source = (via.group("via") + " dated " + via.group("date")) if via else text[:200]
    url = next((u for u in links if "NotificationUser" in u or "rbi.org.in" in u), None)
    return FootnoteLink(
        action=ACTION_FOR_VERB[verb.group("verb").lower()],
        source_ref_text=source.strip(),
        source_url=url,
        effective_from=when,
        old_text=old_text or None,
    )
