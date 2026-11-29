from pathlib import Path

import httpx
import pytest
from rbi_fakes import CHALLENGE, FakeRBI, router

from reglens_ingest.http import BlockedError, DisallowedError, PoliteClient


class FakeTime:
    def __init__(self) -> None:
        self.now = 0.0
        self.sleeps: list[float] = []

    def clock(self) -> float:
        return self.now

    def sleep(self, seconds: float) -> None:
        self.sleeps.append(seconds)
        self.now += seconds


def _client(transport: httpx.BaseTransport, t: FakeTime, **kw: object) -> PoliteClient:
    return PoliteClient(
        user_agent="RegLens-test",
        delay_seconds=3.0,
        transport=transport,
        sleep=t.sleep,
        clock=t.clock,
        **kw,  # type: ignore[arg-type]
    )


def test_waits_between_requests_to_the_same_host() -> None:
    t = FakeTime()
    with _client(FakeRBI().transport(), t) as c:
        c.get("https://www.rbi.org.in/notifications_rss.xml", use_cache=False)
        c.get("https://www.rbi.org.in/notifications_rss.xml", use_cache=False)
    # robots.txt, feed, feed: two waits of 3s each, no request faster than the delay
    assert t.sleeps == [3.0, 3.0]


def test_cache_avoids_repeat_downloads(tmp_path: Path) -> None:
    fake = FakeRBI()
    url = "https://www.rbi.org.in/Scripts/NotificationUser.aspx?Id=900&Mode=0"
    with _client(fake.transport(), FakeTime(), cache_dir=tmp_path) as c:
        first = c.get(url)
        second = c.get(url)
    assert not first.from_cache and second.from_cache
    assert fake.hits["www.rbi.org.in/Scripts/NotificationUser.aspx"] == 1


def test_robots_418_means_no_rules_per_rfc9309() -> None:
    with _client(FakeRBI().transport(), FakeTime()) as c:
        c.get("https://www.rbi.org.in/notifications_rss.xml", use_cache=False)
        assert "allow all" in c.robots_status["www.rbi.org.in"]


def test_robots_rules_are_respected() -> None:
    transport = router(
        {
            "/robots.txt": lambda _: httpx.Response(200, text="User-agent: *\nDisallow: /private"),
            "/private/x": lambda _: httpx.Response(200, text="secret"),
        }
    )
    with _client(transport, FakeTime()) as c, pytest.raises(DisallowedError):
        c.get("https://example.org/private/x")


def test_robots_5xx_disallows_the_host() -> None:
    transport = router({"/robots.txt": lambda _: httpx.Response(500)})
    with _client(transport, FakeTime(), max_retries=0) as c, pytest.raises(DisallowedError):
        c.get("https://example.org/page")


def test_bot_challenge_raises_and_is_not_retried() -> None:
    fake = FakeRBI(pdfs_blocked=True)
    with _client(fake.transport(), FakeTime()) as c, pytest.raises(BlockedError):
        c.get("https://rbidocs.rbi.org.in/rdocs/notification/PDFs/NOTI900.PDF", expect_pdf=True)
    assert fake.hits["rbidocs.rbi.org.in/rdocs/notification/PDFs/NOTI900.PDF"] == 1


def test_html_challenge_page_is_detected_even_without_expect_pdf() -> None:
    transport = router(
        {
            "/robots.txt": lambda _: httpx.Response(404),
            "/page": lambda _: httpx.Response(200, html=CHALLENGE.decode()),
        }
    )
    with _client(transport, FakeTime()) as c, pytest.raises(BlockedError):
        c.get("https://example.org/page")


def test_429_honours_retry_after_then_succeeds() -> None:
    calls = {"n": 0}

    def flaky(_: httpx.Request) -> httpx.Response:
        calls["n"] += 1
        if calls["n"] == 1:
            return httpx.Response(429, headers={"retry-after": "7"})
        return httpx.Response(200, text="ok")

    t = FakeTime()
    transport = router({"/robots.txt": lambda _: httpx.Response(404), "/page": flaky})
    with _client(transport, t) as c:
        assert c.get("https://example.org/page", use_cache=False).content == b"ok"
    assert 7.0 in t.sleeps


def test_403_raises_blocked_without_retry() -> None:
    calls = {"n": 0}

    def forbidden(_: httpx.Request) -> httpx.Response:
        calls["n"] += 1
        return httpx.Response(403)

    transport = router({"/robots.txt": lambda _: httpx.Response(404), "/page": forbidden})
    with _client(transport, FakeTime()) as c, pytest.raises(BlockedError):
        c.get("https://example.org/page")
    assert calls["n"] == 1
