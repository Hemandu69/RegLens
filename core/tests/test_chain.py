"""Fallback chain: order, cooldowns, daily limits, free-only parsing."""

from collections.abc import Iterator
from datetime import date

import pytest
from pydantic import SecretStr
from sqlalchemy import delete
from sqlalchemy.orm import Session, sessionmaker

from reglens_core.answering import ProviderError, ScriptedProvider
from reglens_core.answering.chain import (
    ChainEntry,
    DbUsageStore,
    FallbackChain,
    MemoryUsageStore,
    build_chain,
    parse_chain_spec,
)
from reglens_core.answering.providers import NotFreeError
from reglens_core.config import Settings
from reglens_core.db.models import LLMUsage


class Clock:
    def __init__(self) -> None:
        self.t = 1000.0

    def __call__(self) -> float:
        return self.t


def _chain(*providers: ScriptedProvider, limits=None, usage=None, clock=None, day=None):  # type: ignore[no-untyped-def]
    limits = limits or [None] * len(providers)
    entries = [ChainEntry(p, lim) for p, lim in zip(providers, limits, strict=True)]
    return FallbackChain(entries, usage or MemoryUsageStore(), clock or Clock(),
                         (lambda: day or date(2026, 11, 28)))  # fmt: skip


def test_first_available_provider_answers() -> None:
    a, b = ScriptedProvider(["A"], "groq", "kimi"), ScriptedProvider(["B"], "gemini", "flash")
    r = _chain(a, b).complete("s", "u")
    assert (r.text, r.provider) == ("A", "groq") and b.calls == []


def test_rate_limited_provider_falls_through_and_cools_down() -> None:
    clock = Clock()
    a = ScriptedProvider([ProviderError("429", quota=True), "A-later"], "groq", "kimi")
    b = ScriptedProvider(["B1", "B2"], "gemini", "flash")
    chain = _chain(a, b, clock=clock)
    assert chain.complete("s", "u").text == "B1"
    assert chain.complete("s", "u").text == "B2"  # groq still cooling: not even tried
    assert len(a.calls) == 1
    clock.t += 61  # 1-minute back-off over
    assert chain.complete("s", "u").text == "A-later"


def test_retry_after_and_escalating_backoff() -> None:
    clock = Clock()
    a = ScriptedProvider(
        [ProviderError("429", quota=True, retry_after=600), ProviderError("429", quota=True)],
        "groq", "kimi",
    )  # fmt: skip
    b = ScriptedProvider(["B"] * 5, "gemini", "flash")
    chain = _chain(a, b, clock=clock)
    chain.complete("s", "u")
    assert chain.entries[0].cooling_until == pytest.approx(clock.t + 600)  # honours Retry-After
    clock.t += 601
    chain.complete("s", "u")
    assert chain.entries[0].cooling_until == pytest.approx(clock.t + 300)  # 2nd 429 in a row: 5 min


def test_daily_limit_stops_before_the_provider_refuses() -> None:
    usage = MemoryUsageStore()
    a = ScriptedProvider(["A1", "A2", "A3"], "groq", "kimi")
    b = ScriptedProvider(["B1"], "gemini", "flash")
    chain = _chain(a, b, limits=[2, None], usage=usage)
    assert [chain.complete("s", "u").text for _ in range(3)] == ["A1", "A2", "B1"]
    assert chain.status()[0]["available"] is False
    tomorrow = _chain(ScriptedProvider(["A-new-day"], "groq", "kimi"), limits=[2], usage=usage,
                      day=date(2026, 11, 29))  # fmt: skip
    assert tomorrow.complete("s", "u").text == "A-new-day"


def test_all_exhausted_raises_quota_error() -> None:
    a = ScriptedProvider([ProviderError("429", quota=True)], "groq", "kimi")
    b = ScriptedProvider([ProviderError("429", quota=True)], "gemini", "flash")
    with pytest.raises(ProviderError) as info:
        _chain(a, b).complete("s", "u")
    assert info.value.quota and "groq:kimi" in str(info.value) and "gemini:flash" in str(info.value)


def test_server_errors_fall_through_without_quota_flag() -> None:
    a = ScriptedProvider([ProviderError("503", retryable=True)], "groq", "kimi")
    with pytest.raises(ProviderError) as info:
        _chain(a).complete("s", "u")
    assert not info.value.quota


@pytest.mark.parametrize(
    ("spec", "parsed"),
    [
        ("groq:qwen/qwen3-32b@900", [("groq", "qwen/qwen3-32b", 900)]),
        ("ollama:qwen2.5:7b-instruct", [("ollama", "qwen2.5:7b-instruct", None)]),
        (
            " openrouter:deepseek/deepseek-chat-v3.1:free@45 , gemini:gemini-3.5-flash-lite ",
            [("openrouter", "deepseek/deepseek-chat-v3.1:free", 45),
             ("gemini", "gemini-3.5-flash-lite", None)],
        ),
        ("gemini", [("gemini", "", None)]),
    ],
)  # fmt: skip
def test_parse_chain_spec(spec: str, parsed: list) -> None:  # type: ignore[type-arg]
    assert parse_chain_spec(spec) == parsed


def test_build_chain_skips_missing_keys_but_refuses_paid() -> None:
    cfg = Settings(groq_api_key=SecretStr("k"), gemini_api_key=None)
    chain = build_chain(
        "groq:qwen/qwen3-32b@900, gemini:gemini-3.5-flash-lite, ollama:qwen2.5:7b", cfg
    )
    assert chain is not None
    assert [e.key for e in chain.entries] == ["groq:qwen/qwen3-32b", "ollama:qwen2.5:7b"]
    assert chain.entries[0].daily_limit == 900
    with pytest.raises(NotFreeError):
        build_chain("groq:qwen/qwen3-32b, openrouter:openai/gpt-5", cfg)
    with pytest.raises(ValueError, match="pasted"):  # LLM_CHAIN=LLM_CHAIN=gemini:...
        build_chain("LLM_CHAIN=gemini:gemini-3.5-flash-lite, groq:qwen/qwen3-32b", cfg)


@pytest.fixture
def factory(session_factory: sessionmaker[Session]) -> Iterator[sessionmaker[Session]]:
    yield session_factory
    with session_factory.begin() as s:
        s.execute(delete(LLMUsage))


def test_db_usage_store_counts_survive_restarts(factory: sessionmaker[Session]) -> None:
    day = date(2026, 11, 28)
    store = DbUsageStore(factory)
    store.record("groq", "kimi", day, 100, 20)
    store.record("groq", "kimi", day, 50, 10)
    store.record("groq", "kimi", day, 0, 0, rate_limited=True)
    assert DbUsageStore(factory).requests_today("groq", "kimi", day) == 2  # a new instance
    with factory() as s:
        row = s.get_one(LLMUsage, ("groq", "kimi", day))
    assert (row.prompt_tokens, row.completion_tokens, row.rate_limited) == (150, 30, 1)
