import pytest

from reglens_core.answering.validate import LLMAnswer, LLMClaim, check, numbers_in, parse

SOURCES = {
    "S1": "[S1] RBI/DBR/2015-16/18 - KYC, paragraph 46(b)\npreserve records for at least five "
    "years after the business relationship is ended",
    "S2": "[S2] RBI/DBR/2015-16/18 - KYC, paragraph 23(iii)\nthe balance does not exceed "
    "rupees 50,000 at any point of time",
}


def test_parse_accepts_fenced_json() -> None:
    ans = parse(
        '```json\n{"status": "answered", "claims": [{"text": "x", "sources": ["S1"]}]}\n```'
    )
    assert ans.status == "answered" and ans.claims[0].sources == ["S1"]


@pytest.mark.parametrize("raw", ["not json at all", '{"status": "maybe"}', '{"claims": "x"}'])
def test_parse_rejects_bad_shapes(raw: str) -> None:
    with pytest.raises(ValueError):
        parse(raw)


def _ans(*claims: tuple[str, list[str]], status: str = "answered") -> LLMAnswer:
    return LLMAnswer(status=status, claims=[LLMClaim(text=t, sources=s) for t, s in claims])  # type: ignore[arg-type]


def test_valid_answer_has_no_problems() -> None:
    ans = _ans(
        ("Records must be kept for at least five years (para 46(b)).", ["S1"]),
        ("A small account balance can't exceed Rs 50,000.", ["S2"]),
    )
    assert check(ans, SOURCES) == []


def test_invented_citation_is_rejected() -> None:
    problems = check(_ans(("Records are kept for five years.", ["S7"])), SOURCES)
    assert problems and "S7" in problems[0]


def test_uncited_claim_is_rejected() -> None:
    assert check(_ans(("Records are kept for five years.", [])), SOURCES)


def test_wrong_number_is_rejected_even_with_a_valid_citation() -> None:
    problems = check(_ans(("The small account limit is Rs 1,00,000.", ["S2"])), SOURCES)
    assert problems and "100000" in problems[0]


def test_number_must_be_in_the_cited_source_not_any_source() -> None:
    problems = check(_ans(("Records are kept until the balance reaches 50,000.", ["S1"])), SOURCES)
    assert problems  # 50,000 is in S2, but the claim only cites S1


def test_answered_without_claims_is_rejected_but_not_covered_is_fine() -> None:
    assert check(_ans(), SOURCES)
    assert check(_ans(status="not_covered"), SOURCES) == []


def test_numbers_in() -> None:
    assert numbers_in("Rs 50,000 or 1,00,000 within 30 days, 10.5 percent, para 46(b)") == {
        "50000",
        "100000",
        "30",
        "10.5",
        "46",
    }


def test_parse_strips_reasoning_blocks() -> None:
    reasoning = "<think>The user asks about records... {not json}</think>"
    raw = reasoning + "\n" + '{"status": "not_covered"}'
    assert parse(raw).status == "not_covered"
