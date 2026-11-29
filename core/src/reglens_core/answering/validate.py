"""Check an LLM answer before anyone sees it (hard rule 1).

Deterministic checks, all cheap:
1. It is JSON in the expected shape.
2. "answered" has at least one claim; every claim cites at least one source.
3. Every cited label was in the context (no invented citations).
4. Every number in a claim (amounts, periods, percentages, paragraph numbers) appears in at
   least one of the paragraphs that claim cites. This catches the worst failure for a
   compliance tool: a confident, wrong figure.

What this can't check is whether the cited paragraph *really* supports the claim's meaning.
That is citation precision, measured with an LLM judge and the hand-checked set (plan D2).
"""

import json
import re
from typing import Literal

from pydantic import BaseModel, Field, ValidationError

MAX_CLAIM_CHARS = 700


class LLMClaim(BaseModel):
    text: str = Field(min_length=1, max_length=MAX_CLAIM_CHARS)
    sources: list[str] = Field(default_factory=list)


class LLMAnswer(BaseModel):
    status: Literal["answered", "not_covered"]
    claims: list[LLMClaim] = Field(default_factory=list)
    missing: str = ""


_FENCE = re.compile(r"^```(?:json)?\s*|\s*```$", re.I)
# Reasoning models (DeepSeek-R1, Qwen thinking) put their reasoning before the answer.
_THINK = re.compile(r"<think>.*?</think>", re.S | re.I)
# 50,000 / 10 / 15.5 / 2023 -- but not single digits inside labels like "S2" or "(ii)"
_NUMBER = re.compile(r"(?<![\w.])(\d{1,3}(?:,\d{2,3})+|\d+(?:\.\d+)?)(?![\w])")


def parse(text: str) -> LLMAnswer:
    raw = _FENCE.sub("", _THINK.sub("", text).strip())
    start, end = raw.find("{"), raw.rfind("}")
    if start == -1 or end == -1:
        raise ValueError("reply is not JSON")
    try:
        return LLMAnswer.model_validate(json.loads(raw[start : end + 1]))
    except (json.JSONDecodeError, ValidationError) as exc:
        raise ValueError(f"reply is not valid answer JSON: {str(exc)[:300]}") from exc


def numbers_in(text: str) -> set[str]:
    return {m.replace(",", "") for m in _NUMBER.findall(text)}


def check(answer: LLMAnswer, sources: dict[str, str]) -> list[str]:
    """Problems with the answer ([] = valid). sources: label -> paragraph text."""
    problems: list[str] = []
    if answer.status == "answered" and not answer.claims:
        problems.append('status is "answered" but there are no claims')
    for i, claim in enumerate(answer.claims, start=1):
        if not claim.sources:
            problems.append(f"claim {i} cites no source")
            continue
        unknown = [s for s in claim.sources if s not in sources]
        if unknown:
            problems.append(f"claim {i} cites {unknown}, which are not in the sources")
            continue
        cited_numbers = set().union(*(numbers_in(sources[s]) for s in claim.sources))
        missing = sorted(numbers_in(claim.text) - cited_numbers)
        if missing:
            problems.append(
                f"claim {i} states {missing}, which do not appear in its cited sources "
                f"{claim.sources}"
            )
    return problems
