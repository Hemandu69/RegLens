"""Polite HTTP client for rbi.org.in.

- One request per host every `delay_seconds` (default 3s), generic User-Agent.
- robots.txt checked per host, with RFC 9309 semantics: 4xx means "no rules" (allowed),
  5xx or a network error means "assume everything is disallowed" for this run.
- On-disk cache, so re-runs don't re-download pages we already have.
- Bot challenges (WAF pages, 403/418) raise BlockedError and are never retried or worked
  around. The caller falls back to a manual download instead.
"""

import hashlib
import json
import logging
import time
import urllib.robotparser
from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from urllib.parse import urlsplit

import httpx

log = logging.getLogger(__name__)

RETRYABLE = {429, 500, 502, 503, 504}
MAX_RETRY_AFTER_SECONDS = 60.0
CHALLENGE_MARKERS = (b"TSPD", b"Unauthorised Access", b"You are not authorized")


class BlockedError(Exception):
    """The site refused automated access (bot challenge, 403, 418). Do not retry."""


class DisallowedError(Exception):
    """robots.txt disallows this URL for our User-Agent."""


@dataclass(frozen=True)
class FetchResult:
    url: str
    status: int
    content: bytes
    content_type: str
    from_cache: bool = False


def looks_like_challenge(content: bytes, content_type: str) -> bool:
    if "html" not in content_type.lower():
        return False
    head = content[:20_000]
    return any(marker in head for marker in CHALLENGE_MARKERS)


@dataclass(frozen=True)
class RobotsPolicy:
    """What robots.txt lets us do on one host: everything, nothing, or what the rules say."""

    mode: str  # "allow_all" | "disallow_all" | "rules"
    note: str
    parser: urllib.robotparser.RobotFileParser | None = None

    @classmethod
    def allow_all(cls, why: str) -> "RobotsPolicy":
        return cls("allow_all", f"{why}: allow all")

    @classmethod
    def disallow_all(cls, why: str) -> "RobotsPolicy":
        return cls("disallow_all", f"{why}: disallow all")

    @classmethod
    def parse(cls, body: str) -> "RobotsPolicy":
        rp = urllib.robotparser.RobotFileParser()
        rp.parse(body.splitlines())
        return cls("rules", "200: rules parsed", rp)

    def allows(self, user_agent: str, url: str) -> bool:
        if self.mode == "rules" and self.parser is not None:
            return self.parser.can_fetch(user_agent, url)
        return self.mode == "allow_all"


class PoliteClient:
    def __init__(
        self,
        *,
        user_agent: str,
        delay_seconds: float = 3.0,
        cache_dir: Path | None = None,
        max_retries: int = 2,
        timeout: float = 30.0,
        transport: httpx.BaseTransport | None = None,
        sleep: Callable[[float], None] = time.sleep,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        self.user_agent = user_agent
        self.delay_seconds = delay_seconds
        self.cache_dir = cache_dir
        self.max_retries = max_retries
        self._sleep = sleep
        self._clock = clock
        self._last_request: dict[str, float] = {}
        self._robots: dict[str, RobotsPolicy] = {}
        self.robots_status: dict[str, str] = {}
        self._http = httpx.Client(
            headers={"User-Agent": user_agent},
            timeout=timeout,
            follow_redirects=True,
            transport=transport,
        )

    def __enter__(self) -> "PoliteClient":
        return self

    def __exit__(self, *_: object) -> None:
        self.close()

    def close(self) -> None:
        self._http.close()

    # ------------------------------------------------------------------ public

    def get(self, url: str, *, use_cache: bool = True, expect_pdf: bool = False) -> FetchResult:
        if use_cache and (cached := self._cache_read(url)) is not None:
            return cached
        if not self._allowed(url):
            raise DisallowedError(url)

        res = self._request(url)
        if res.status in (403, 418) or looks_like_challenge(res.content, res.content_type):
            raise BlockedError(f"{res.status} bot challenge or refusal: {url}")
        if expect_pdf and not res.content.startswith(b"%PDF"):
            raise BlockedError(f"expected a PDF, got {res.content_type}: {url}")
        if res.status >= 400:
            raise httpx.HTTPStatusError(
                f"HTTP {res.status} for {url}",
                request=httpx.Request("GET", url),
                response=httpx.Response(res.status),
            )
        if use_cache:
            self._cache_write(url, res)  # keyed by the requested URL, not the redirect target
        return res

    # ------------------------------------------------------------------ internals

    def _wait_for_slot(self, host: str) -> None:
        last = self._last_request.get(host)
        if last is not None:
            remaining = self.delay_seconds - (self._clock() - last)
            if remaining > 0:
                self._sleep(remaining)
        self._last_request[host] = self._clock()

    def _request(self, url: str) -> FetchResult:
        host = urlsplit(url).netloc
        attempt = 0
        while True:
            self._wait_for_slot(host)
            try:
                r = self._http.get(url)
            except httpx.TransportError:
                if attempt >= self.max_retries:
                    raise
                attempt += 1
                self._sleep(self.delay_seconds * 2**attempt)
                continue

            if r.status_code in RETRYABLE and attempt < self.max_retries:
                attempt += 1
                self._sleep(self._retry_after(r) or self.delay_seconds * 2**attempt)
                continue
            return FetchResult(
                url=str(r.url),
                status=r.status_code,
                content=r.content,
                content_type=r.headers.get("content-type", ""),
            )

    @staticmethod
    def _retry_after(r: httpx.Response) -> float | None:
        value = r.headers.get("retry-after")
        if value and value.strip().isdigit():
            return min(float(value), MAX_RETRY_AFTER_SECONDS)
        return None

    def _allowed(self, url: str) -> bool:
        parts = urlsplit(url)
        host = parts.netloc
        if host not in self._robots:
            self._robots[host] = self._load_robots(f"{parts.scheme}://{host}/robots.txt", host)
        return self._robots[host].allows(self.user_agent, url)

    def _load_robots(self, robots_url: str, host: str) -> "RobotsPolicy":
        try:
            res = self._request(robots_url)
        except httpx.TransportError:
            policy = RobotsPolicy.disallow_all("unreachable")
        else:
            if res.status >= 500:
                policy = RobotsPolicy.disallow_all(f"{res.status}")
            elif res.status >= 400:
                policy = RobotsPolicy.allow_all(f"{res.status}, RFC 9309 'unavailable'")
            elif "text/plain" not in res.content_type.lower():
                # e.g. an HTML bot-challenge page instead of robots.txt: no usable rules.
                policy = RobotsPolicy.allow_all(f"{res.status} {res.content_type}, no rules")
            else:
                policy = RobotsPolicy.parse(res.content.decode("utf-8", errors="replace"))
        self.robots_status[host] = policy.note
        log.info("robots.txt for %s -> %s", host, policy.note)
        return policy

    def _cache_paths(self, url: str) -> tuple[Path, Path] | None:
        if self.cache_dir is None:
            return None
        key = hashlib.sha256(url.encode()).hexdigest()
        return self.cache_dir / f"{key}.body", self.cache_dir / f"{key}.json"

    def _cache_read(self, url: str) -> FetchResult | None:
        paths = self._cache_paths(url)
        if paths is None or not paths[0].exists() or not paths[1].exists():
            return None
        meta = json.loads(paths[1].read_text())
        return FetchResult(
            url=meta["url"],
            status=meta["status"],
            content=paths[0].read_bytes(),
            content_type=meta["content_type"],
            from_cache=True,
        )

    def _cache_write(self, url: str, res: FetchResult) -> None:
        paths = self._cache_paths(url)
        if paths is None:
            return
        paths[0].parent.mkdir(parents=True, exist_ok=True)
        paths[0].write_bytes(res.content)
        meta = {
            "url": res.url,
            "status": res.status,
            "content_type": res.content_type,
            "fetched_at": datetime.now(UTC).isoformat(),
        }
        paths[1].write_text(json.dumps(meta))
