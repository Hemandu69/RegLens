# ruff: noqa: E501
import pytest

from reglens_core.recurrence import detect


@pytest.mark.parametrize(
    ("text", "rule", "label"),
    [
        ("review risk categorisation at least once in every six months", "FREQ=MONTHLY;INTERVAL=6", "every 6 months"),
        ("carry out the audit annually", "FREQ=YEARLY", "every year"),
        ("submit the return quarterly", "FREQ=MONTHLY;INTERVAL=3", "every 3 months"),
        ("half-yearly review by the Board", "FREQ=MONTHLY;INTERVAL=6", "every 6 months"),
        ("once in every two years", "FREQ=YEARLY;INTERVAL=2", "every 2 years"),
        ("every 12 months", "FREQ=YEARLY", "every year"),
        ("report every quarter", "FREQ=MONTHLY;INTERVAL=3", "every 3 months"),
    ],
)  # fmt: skip
def test_detects_one_stated_interval(text: str, rule: str, label: str) -> None:
    r = detect(text)
    assert r is not None and (r.rrule, r.label) == (rule, label)


def test_ambiguous_or_absent_is_none() -> None:
    kyc = ("at least once in every two years for high-risk customers, once in every eight "
           "years for medium risk and once in every 10 years for low-risk")  # fmt: skip
    assert detect(kyc) is None  # three intervals: don't guess
    assert detect("within three working days", "immediately") is None
    assert detect(None, "") is None
    assert detect("in a year", "the yearly", "annually") is not None  # same interval twice is fine
