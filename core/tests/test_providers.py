"""Provider request/response mapping against mock HTTP (no network, no keys)."""

import json

import httpx
import pytest
from pydantic import SecretStr

from reglens_core.answering.providers import (
    GeminiProvider,
    NotFreeError,
    OpenAICompatibleProvider,
    ProviderError,
    build_provider,
    make_provider,
)
from reglens_core.config import Settings


def _transport(
    status: int, body: dict, seen: list[httpx.Request], headers: dict[str, str] | None = None
) -> httpx.MockTransport:
    def handle(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        return httpx.Response(status, json=body, headers=headers)

    return httpx.MockTransport(handle)


def _openai(name: str, seen: list[httpx.Request], status: int = 200, body: dict | None = None,
            json_mode: bool = True, headers: dict[str, str] | None = None,
            ) -> OpenAICompatibleProvider:  # fmt: skip
    body = body or {
        "choices": [{"message": {"content": "{}"}}],
        "model": "m",
        "usage": {"prompt_tokens": 50, "completion_tokens": 2},
    }
    return OpenAICompatibleProvider(
        "k", "m", transport=_transport(status, body, seen, headers), name=name,
        base_url="https://example.test/v1", json_mode=json_mode,
    )  # fmt: skip


def test_gemini_request_and_parse() -> None:
    seen: list[httpx.Request] = []
    body = {
        "candidates": [{"content": {"parts": [{"text": '{"status": "not_covered"}'}]}}],
        "usageMetadata": {"promptTokenCount": 120, "candidatesTokenCount": 8},
    }
    p = GeminiProvider("secret-key", "gemini-x", transport=_transport(200, body, seen))
    r = p.complete("sys", "user")
    assert r.text == '{"status": "not_covered"}' and r.prompt_tokens == 120
    assert r.provider == "gemini"
    req = seen[0]
    assert req.headers["x-goog-api-key"] == "secret-key"
    assert "secret-key" not in str(req.url)  # keys never in URLs
    sent = json.loads(req.content)
    assert sent["generationConfig"]["responseMimeType"] == "application/json"
    assert sent["systemInstruction"]["parts"][0]["text"] == "sys"


def test_openai_compatible_request_and_parse() -> None:
    seen: list[httpx.Request] = []
    r = _openai("groq", seen).complete("sys", "user")
    assert r.completion_tokens == 2 and r.provider == "groq"
    sent = json.loads(seen[0].content)
    assert sent["response_format"] == {"type": "json_object"}
    assert sent["messages"][0] == {"role": "system", "content": "sys"}
    assert seen[0].headers["authorization"] == "Bearer k"
    assert str(seen[0].url) == "https://example.test/v1/chat/completions"


def test_json_mode_can_be_off_for_models_that_reject_it() -> None:
    seen: list[httpx.Request] = []
    _openai("openrouter", seen, json_mode=False).complete("sys", "user")
    assert "response_format" not in json.loads(seen[0].content)
    assert seen[0].headers["x-title"] == "RegLens"


def test_error_in_a_200_body_is_retryable() -> None:
    p = _openai("openrouter", [], body={"error": {"message": "provider overloaded"}})
    with pytest.raises(ProviderError) as info:
        p.complete("s", "u")
    assert info.value.retryable


@pytest.mark.parametrize(
    ("status", "quota", "retryable"), [(429, True, False), (503, False, True), (401, False, False)]
)
def test_errors_are_classified(status: int, quota: bool, retryable: bool) -> None:
    p = _openai("groq", [], status=status, body={"error": "x"})
    with pytest.raises(ProviderError) as info:
        p.complete("s", "u")
    assert (info.value.quota, info.value.retryable) == (quota, retryable)


def test_retry_after_is_passed_on() -> None:
    p = _openai("groq", [], status=429, body={"error": "x"}, headers={"retry-after": "42"})
    with pytest.raises(ProviderError) as info:
        p.complete("s", "u")
    assert info.value.retry_after == 42.0


def test_error_messages_never_echo_the_key() -> None:
    p = OpenAICompatibleProvider(
        "sk-very-secret", "m", name="groq", base_url="https://example.test/v1",
        transport=_transport(401, {"bad key": "sk-very-secret"}, []),
    )  # fmt: skip
    with pytest.raises(ProviderError) as info:
        p.complete("s", "u")
    assert "sk-very-secret" not in str(info.value)


def _cfg(**kw: object) -> Settings:
    keys = {f"{n}_api_key": SecretStr("k") for n in ("gemini", "groq", "openrouter")}
    return Settings(**(keys | kw))  # type: ignore[arg-type]


@pytest.mark.parametrize(
    ("name", "model"),
    [
        ("anthropic", "claude-haiku-5-5"),  # paid: not supported
        ("cerebras", "llama-3.3-70b"),  # sign-up needs payment details: not supported
        ("deepseek", "deepseek-chat"),  # DeepSeek's own API is paid
        ("openrouter", "deepseek/deepseek-chat"),  # billed if the account has credits
        ("openrouter", "openai/gpt-5"),
    ],
)
def test_anything_that_could_bill_is_refused(name: str, model: str) -> None:
    with pytest.raises(NotFreeError):
        build_provider(name, model, _cfg())


def test_free_providers_build_with_their_endpoints() -> None:
    cfg = _cfg(ollama_base_url="http://10.0.0.5:11434/v1")
    groq = build_provider("groq", "qwen/qwen3-32b", cfg)
    router = build_provider("openrouter", "deepseek/deepseek-chat-v3.1:free", cfg)
    ollama = build_provider("ollama", "qwen2.5:7b-instruct", cfg)
    assert isinstance(groq, OpenAICompatibleProvider) and groq.base_url.endswith(
        "groq.com/openai/v1"
    )
    assert isinstance(router, OpenAICompatibleProvider) and not router.json_mode
    assert isinstance(ollama, OpenAICompatibleProvider)
    assert ollama.base_url == "http://10.0.0.5:11434/v1" and ollama.api_key == ""
    assert isinstance(build_provider("gemini", "", cfg), GeminiProvider)


def test_key_with_pasted_setting_name_is_refused() -> None:
    cfg = Settings(groq_api_key=SecretStr("GROQ_API_KEY=gsk_abc"))
    with pytest.raises(ValueError, match="setting name"):
        build_provider("groq", "m", cfg)


def test_missing_key_is_a_value_error_but_ollama_needs_none() -> None:
    with pytest.raises(ValueError, match="GROQ_API_KEY"):
        build_provider("groq", "m", Settings(groq_api_key=None))
    assert build_provider("ollama", "", Settings()).model == "qwen2.5:7b-instruct"


def test_make_provider() -> None:
    assert make_provider(Settings(llm_provider="gemini", gemini_api_key=None, llm_chain="")) is None
    assert make_provider(Settings(llm_provider="none", llm_chain="")) is None
    p = make_provider(_cfg(llm_provider="groq", llm_model="", llm_chain=""))
    assert p is not None and p.name == "groq" and p.model == "qwen/qwen3.8-27b"
    with pytest.raises(NotFreeError):
        make_provider(_cfg(llm_provider="anthropic", llm_chain=""))
