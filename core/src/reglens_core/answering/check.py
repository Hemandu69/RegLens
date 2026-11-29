"""Check the free LLM setup: keys present, models available, a test call works.

    uv run python -m reglens_core.answering.check

With LLM_CHAIN set, every entry is checked on its own (one tiny request each), so you know
which links of the chain actually work before users depend on them.
"""

import sys

from reglens_core.answering.chain import FallbackChain
from reglens_core.answering.providers import (
    FREE_PROVIDERS,
    ChainConfigError,
    LLMProvider,
    NotFreeError,
    ProviderError,
    make_provider,
)
from reglens_core.config import settings


def _check_one(p: LLMProvider) -> bool:
    print(f"\n{p.name}:{p.model}")
    print(f"  notice: {p.data_notice}")
    try:
        models = p.list_models()
        listed = p.model in models
        print(f"  {len(models)} models listed; configured model listed: {listed}")
        if not listed:
            near = [m for m in models if p.model.split("/")[-1].split(":")[0][:6] in m][:8]
            print(f"  similar: {near or models[:8]}")
    except ProviderError as exc:
        print(f"  could not list models: {exc}")
    try:
        # 400 tokens: reasoning models (gpt-oss, Nemotron) think before answering.
        r = p.complete('Reply with JSON only: {"ok": true}', "Ping. Answer as JSON.", 400)
    except ProviderError as exc:
        print(f"  test call FAILED: {exc}")
        return False
    print(f"  test call ok in {r.latency_ms:.0f} ms: {r.text.strip()[:60]}")
    return True


def main() -> int:
    try:
        provider = make_provider()
    except (NotFreeError, ChainConfigError) as exc:
        print(f"Refused: {exc}")
        return 1
    if provider is None:
        print(f"No free LLM configured (LLM_CHAIN or LLM_PROVIDER). Free providers: "
              f"{', '.join(FREE_PROVIDERS)}. Put keys in .env (never commit it).")  # fmt: skip
        return 1
    if isinstance(provider, FallbackChain):
        print(f"Fallback chain with {len(provider.entries)} entries (in order):")
        results = [_check_one(e.provider) for e in provider.entries]
        print(f"\n{sum(results)}/{len(results)} entries working.")
        return 0 if any(results) else 1
    return 0 if _check_one(provider) else 1


if __name__ == "__main__":
    if settings.llm_chain and settings.llm_provider:
        print("(LLM_CHAIN is set: it takes precedence over LLM_PROVIDER)")
    sys.exit(main())
