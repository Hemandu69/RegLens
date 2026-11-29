"""Parse RBI RSS feeds, the site's official channel for automated readers."""

from dataclasses import dataclass
from datetime import datetime
from email.utils import parsedate_to_datetime
from urllib.parse import parse_qs, urlsplit
from zoneinfo import ZoneInfo

from lxml import etree

IST = ZoneInfo("Asia/Kolkata")
NOTIFICATIONS_FEED = "https://www.rbi.org.in/notifications_rss.xml"


@dataclass(frozen=True)
class FeedItem:
    title: str
    url: str  # canonical detail-page URL
    rbi_id: int | None
    published_at: datetime | None


def canonical_detail_url(link: str) -> tuple[str, int | None]:
    """RBI links vary in case and scheme (scripts/Scripts, http/https). Normalise them so the
    same notification always maps to one `documents.url`."""
    parts = urlsplit(link.strip())
    page = parts.path.rsplit("/", 1)[-1]
    query = {k.lower(): v for k, v in parse_qs(parts.query).items()}
    ids = query.get("id")
    if page.lower() == "notificationuser.aspx" and ids and ids[0].isdigit():
        rbi_id = int(ids[0])
        return f"https://www.rbi.org.in/Scripts/NotificationUser.aspx?Id={rbi_id}&Mode=0", rbi_id
    return parts._replace(scheme="https").geturl(), None


def _parse_date(value: str | None) -> datetime | None:
    if not value:
        return None
    try:
        dt = parsedate_to_datetime(value.strip())
    except (TypeError, ValueError):
        return None
    return dt.replace(tzinfo=IST) if dt.tzinfo is None else dt  # RBI omits the zone; it's IST


def parse_rss(content: bytes) -> list[FeedItem]:
    parser = etree.XMLParser(recover=True, resolve_entities=False, no_network=True)
    root = etree.fromstring(content.lstrip(b"\xef\xbb\xbf").strip(), parser=parser)
    if root is None:
        return []
    items = []
    for item in root.iter("item"):
        title = (item.findtext("title") or "").strip()
        link = (item.findtext("link") or "").strip()
        if not title or not link:
            continue
        url, rbi_id = canonical_detail_url(link)
        items.append(FeedItem(title, url, rbi_id, _parse_date(item.findtext("pubDate"))))
    return items
