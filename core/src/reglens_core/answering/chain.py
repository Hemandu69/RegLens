"""Fallback chain over free LLM providers, so answering keeps working when one free tier runs
out.

    LLM_CHAIN="groq:qwen/qwen3.8-27b@900, gemini:gemini-3.5-flash-lite@200,
               openrouter:nvidia/nemotron-3-ultra-550b-a55b:free@45, ollama:qwen2.5:7b-instruct"

Each question goes to the first entry that is available. An entry is skipped while:
- it is cooling down after a 429 (rate limit / quota): for the provider's Retry-After, or
  else an escalating back-off of 1, 5, 30, 60 minutes for repeated 429s;
- it is cooling down after a server error or timeout (30 s) or a configuration error (1 h);
- it has used its daily limit (the "@N" suffix). Requests are counted per UTC day in
  Postgres (llm_usage), so a restart doesn't reset the count. Set N a little below the
  provider's real limit: that way we stop before the provider starts refusing.
If every entry is unavailable, the chain raises a quota ProviderError and the answer shows
"answering is paused" with the sources.

One account per provider. Spreading load over *different* free providers is fine; opening
several accounts on the same provider to get around its limits breaks most providers' terms.

Cooldowns live in memory (one API process on the VM). Usage counts live in the database.
"""

import logging
import threading
import time
from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, date, datetime
from typing import Protocol

from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session, sessionmaker

from reglens_core.answering.providers import (
    DATA_NOTICES,
    ChainConfigError,
    LLMProvider,
    LLMResponse,
    NotFreeError,
    ProviderError,
    build_provider,
)
from reglens_core.config import Settings
from reglens_core.db.models import LLMUsage

log = logging.getLogger(__name__)

QUOTA_BACKOFF_S = (60, 300, 1800, 3600)
SERVER_ERROR_COOLDOWN_S = 30
CONFIG_ERROR_COOLDOWN_S = 3600
MAX_RETRY_AFTER_S = 3600


def utc_today() -> date:
    return datetime.now(UTC).date()


class UsageStore(Protocol):
    def requests_today(self, provider: str, model: str, day: date) -> int: ...

    def record(self, provider: str, model: str, day: date, prompt_tokens: int,
               completion_tokens: int, rate_limited: bool = False) -> None: ...  # fmt: skip


class MemoryUsageStore:
    def __init__(self) -> None:
        self.counts: dict[tuple[str, str, date], int] = {}
        self.limited: dict[tuple[str, str, date], int] = {}

    def requests_today(self, provider: str, model: str, day: date) -> int:
        return self.counts.get((provider, model, day), 0)

    def record(self, provider: str, model: str, day: date, prompt_tokens: int,
               completion_tokens: int, rate_limited: bool = False) -> None:  # fmt: skip
        key = (provider, model, day)
        if rate_limited:
            self.limited[key] = self.limited.get(key, 0) + 1
        else:
            self.counts[key] = self.counts.get(key, 0) + 1


class DbUsageStore:
    def __init__(self, factory: sessionmaker[Session]) -> None:
        self.factory = factory

    def requests_today(self, provider: str, model: str, day: date) -> int:
        with self.factory() as s:
            return (
                s.scalar(
                    select(LLMUsage.requests).where(
                        LLMUsage.provider == provider, LLMUsage.model == model, LLMUsage.day == day
                    )
                )
                or 0
            )

    def record(self, provider: str, model: str, day: date, prompt_tokens: int,
               completion_tokens: int, rate_limited: bool = False) -> None:  # fmt: skip
        values = {
            "provider": provider, "model": model, "day": day,
            "requests": 0 if rate_limited else 1, "rate_limited": int(rate_limited),
            "prompt_tokens": prompt_tokens, "completion_tokens": completion_tokens,
        }  # fmt: skip
        stmt = insert(LLMUsage).values(**values)
        t = LLMUsage.__table__.c
        stmt = stmt.on_conflict_do_update(
            index_elements=["provider", "model", "day"],
            set_={
                "requests": t.requests + stmt.excluded.requests,
                "rate_limited": t.rate_limited + stmt.excluded.rate_limited,
                "prompt_tokens": t.prompt_tokens + stmt.excluded.prompt_tokens,
                "completion_tokens": t.completion_tokens + stmt.excluded.completion_tokens,
            },
        )
        with self.factory.begin() as s:
            s.execute(stmt)


@dataclass
class ChainEntry:
    provider: LLMProvider
    daily_limit: int | None = None
    cooling_until: float = 0.0
    consecutive_429: int = 0
    last_error: str | None = None

    @property
    def key(self) -> str:
        return f"{self.provider.name}:{self.provider.model}"


class FallbackChain:
    name = "chain"

    def __init__(
        self,
        entries: list[ChainEntry],
        usage: UsageStore | None = None,
        clock: Callable[[], float] = time.monotonic,
        today: Callable[[], date] = utc_today,
    ) -> None:
        if not entries:
            raise ValueError("the fallback chain needs at least one provider")
        self.entries = entries
        self.usage = usage or MemoryUsageStore()
        self._clock = clock
        self._today = today
        self._lock = threading.Lock()
        self.last_used: ChainEntry | None = None

    @property
    def model(self) -> str:
        return ", ".join(e.key for e in self.entries)

    @property
    def data_notice(self) -> str:
        names = ", ".join(dict.fromkeys(e.provider.name for e in self.entries))
        return (
            f"Questions are sent to the first available of these free providers: {names}. "
            "Each answer says which one generated it. Don't include confidential information."
        )

    def _available(self, e: ChainEntry, now: float) -> str | None:
        """None if usable, else why not."""
        if e.cooling_until > now:
            return f"cooling down {e.cooling_until - now:.0f}s ({e.last_error})"
        if e.daily_limit is not None:
            used = self.usage.requests_today(e.provider.name, e.provider.model, self._today())
            if used >= e.daily_limit:
                return f"daily limit reached ({used}/{e.daily_limit})"
        return None

    def _cool(self, e: ChainEntry, exc: ProviderError) -> None:
        now = self._clock()
        if exc.quota:
            step = QUOTA_BACKOFF_S[min(e.consecutive_429, len(QUOTA_BACKOFF_S) - 1)]
            wait = min(exc.retry_after, MAX_RETRY_AFTER_S) if exc.retry_after else step
            e.consecutive_429 += 1
        elif exc.retryable:
            wait = SERVER_ERROR_COOLDOWN_S
        else:
            wait = CONFIG_ERROR_COOLDOWN_S
        e.cooling_until = now + wait
        e.last_error = str(exc)[:200]
        log.warning("LLM %s unavailable for %ss: %s", e.key, int(wait), exc)

    def complete(self, system: str, user: str, max_tokens: int = 1500) -> LLMResponse:
        skipped: list[str] = []
        all_quota = True
        for e in self.entries:
            with self._lock:
                why = self._available(e, self._clock())
            if why:
                skipped.append(f"{e.key}: {why}")
                continue
            try:
                r = e.provider.complete(system, user, max_tokens)
            except ProviderError as exc:
                with self._lock:
                    self._cool(e, exc)
                all_quota = all_quota and exc.quota
                if exc.quota:
                    self.usage.record(e.provider.name, e.provider.model, self._today(), 0, 0, True)
                skipped.append(f"{e.key}: {exc}")
                continue
            with self._lock:
                e.consecutive_429 = 0
                self.last_used = e
            self.usage.record(e.provider.name, e.provider.model, self._today(),
                              r.prompt_tokens or 0, r.completion_tokens or 0)  # fmt: skip
            return r
        raise ProviderError(
            "every free provider is unavailable: " + "; ".join(skipped), quota=all_quota
        )

    def list_models(self) -> list[str]:
        return [e.key for e in self.entries]

    def status(self) -> list[dict[str, object]]:
        now = self._clock()
        out = []
        for e in self.entries:
            used = self.usage.requests_today(e.provider.name, e.provider.model, self._today())
            out.append({
                "entry": e.key, "available": self._available(e, now) is None,
                "requests_today": used, "daily_limit": e.daily_limit,
                "cooling_for_s": max(0, round(e.cooling_until - now)), "last_error": e.last_error,
            })  # fmt: skip
        return out


def parse_chain_spec(spec: str) -> list[tuple[str, str, int | None]]:
    """ "groq:qwen/qwen3.8-27b@900, ollama:qwen2.5:7b" -> [(name, model, limit), ...].
    The provider is before the first ":"; model ids may contain ":" themselves."""
    entries = []
    for raw in spec.split(","):
        item = raw.strip()
        if not item:
            continue
        name, sep, rest = item.partition(":")
        if not sep:
            rest = ""
        limit: int | None = None
        model, at, tail = rest.rpartition("@")
        if at and tail.strip().isdigit():
            rest, limit = model, int(tail)
        entries.append((name.strip().lower(), rest.strip(), limit))
    return entries


def build_chain(spec: str, cfg: Settings, usage: UsageStore | None = None) -> FallbackChain | None:
    """Entries without an API key are left out (with a warning); anything that could cost
    money stops startup (NotFreeError)."""
    entries = []
    for name, model, limit in parse_chain_spec(spec):
        try:
            entries.append(ChainEntry(build_provider(name, model, cfg), limit))
        except (NotFreeError, ChainConfigError):
            raise  # stop startup: never silently drop a provider for a typo
        except ValueError as exc:
            log.warning("LLM chain: skipping %s:%s (%s)", name, model, exc)
    return FallbackChain(entries, usage) if entries else None


def notice_for(provider_name: str) -> str | None:
    return DATA_NOTICES.get(provider_name)
