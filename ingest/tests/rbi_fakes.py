"""Synthetic RBI-shaped responses (structure copied from the live site, content made up)."""

from collections import Counter
from collections.abc import Callable

import httpx

FEED = """﻿<?xml version="1.0" encoding="utf-8"?><rss version="2.0"><channel>
<title>NOTIFICATIONS FROM RBI</title>
<item><title><![CDATA[Reserve Bank of India (Payment Banks - Know Your Customer) Amendment Directions, 2026]]></title>
<link>https://www.rbi.org.in/scripts/NotificationUser.aspx?Id=900&amp;Mode=0</link>
<pubDate>Fri, 27 Nov 2026 20:45:00</pubDate></item>
<item><title><![CDATA[Interest Rate on Deposits]]></title>
<link>http://www.rbi.org.in/Scripts/NotificationUser.aspx?Id=901&amp;Mode=0</link>
<pubDate>Thu, 26 Nov 2026 18:00:00</pubDate></item>
</channel></rss>""".encode()


def detail_html(title: str, pdf_name: str | None, body: str = "") -> bytes:
    pdf = (
        f"<a id='APDF_X' target='_blank' href='https://rbidocs.rbi.org.in/rdocs/notification/"
        f"PDFs/{pdf_name}'><img alt='PDF'></a> (<span id='SPDF_X'>241 kb</span>)"
        if pdf_name
        else ""
    )
    return (
        f"<html><body><table class='tablebg' width='100%'><tr><td class='tableheader'>{pdf}</td>"
        f"</tr><tr><td align='center' class='tableheader'><b>{title}</b></td></tr>"
        f"<tr class='tablecontent2'><td>{body}</td></tr></table></body></html>"
    ).encode()


DETAILS = {
    "900": detail_html(
        "Reserve Bank of India (Payment Banks - Know Your Customer) Amendment Directions, 2026",
        "NOTI900.PDF",
    ),
    "901": detail_html(
        "Interest Rate on Deposits",
        "NOTI901.PDF",
        "RBI/2026-27/88<br>DOR.SOG.REC.12/2026-27<br>November 26, 2026<br>All banks ...",
    ),
}

PDF_BYTES = b"%PDF-1.7\n% synthetic test pdf\n"
CHALLENGE = b"<!DOCTYPE html><html><head><script>window['bobcmn']='TSPD_101'</script></head></html>"


class FakeRBI:
    """httpx MockTransport that behaves like rbi.org.in + rbidocs as observed in Nov 2026."""

    def __init__(self, pdfs_blocked: bool = True) -> None:
        self.pdfs_blocked = pdfs_blocked
        self.hits: Counter[str] = Counter()

    def __call__(self, request: httpx.Request) -> httpx.Response:
        host, path = request.url.host, request.url.path
        self.hits[f"{host}{path}"] += 1
        if path == "/robots.txt" and host == "www.rbi.org.in":
            return httpx.Response(418, html="<html>Unauthorised Access</html>")
        if path == "/robots.txt":
            return httpx.Response(200, html=CHALLENGE.decode())
        if path == "/notifications_rss.xml":
            return httpx.Response(200, content=FEED, headers={"content-type": "text/xml"})
        if path.lower() == "/scripts/notificationuser.aspx":
            page = DETAILS.get(request.url.params.get("Id", ""))
            return httpx.Response(200 if page else 404, content=page or b"", headers=_html())
        if path.lower().endswith(".pdf"):
            if self.pdfs_blocked:
                return httpx.Response(200, content=CHALLENGE, headers=_html())
            return httpx.Response(
                200, content=PDF_BYTES + path.encode(), headers={"content-type": "application/pdf"}
            )
        return httpx.Response(404)

    def transport(self) -> httpx.MockTransport:
        return httpx.MockTransport(self)


def _html() -> dict[str, str]:
    return {"content-type": "text/html; charset=utf-8"}


def router(routes: dict[str, Callable[[httpx.Request], httpx.Response]]) -> httpx.MockTransport:
    def handle(request: httpx.Request) -> httpx.Response:
        return routes.get(request.url.path, lambda _: httpx.Response(404))(request)

    return httpx.MockTransport(handle)
