"""Recurring duties: "at least once in every six months", "annually", "quarterly".

Read from an obligation's own words (its action and deadline), deterministically: no LLM.
When the wording gives more than one interval (KYC updation "every two years for high-risk,
eight for medium, ten for low") it is ambiguous for one calendar entry, so nothing is
guessed: the team sets dates per case instead.
"""

import re
from dataclasses import dataclass

NUMBERS = {
    "one": 1, "two": 2, "three": 3, "four": 4, "five": 5, "six": 6, "seven": 7,
    "eight": 8, "nine": 9, "ten": 10, "eleven": 11, "twelve": 12,
}  # fmt: skip

_EVERY = re.compile(
    r"\b(?:once\s+)?(?:in\s+)?every\s+(?:(\d{1,2}|[a-z]+)\s+)?(month|year|quarter|week)s?\b", re.I
)
_WORDS = [
    (re.compile(r"\bhalf[- ]yearly\b|\btwice\s+a\s+year\b|\bbi-?annual(?:ly)?\b", re.I), ("MONTHLY", 6)),  # noqa: E501
    (re.compile(r"\bannual(?:ly)?\b|(?<!half-)(?<!half )\byearly\b|\bonce\s+a\s+year\b|\beach\s+year\b", re.I), ("YEARLY", 1)),  # noqa: E501
    (re.compile(r"\bquarterly\b|\beach\s+quarter\b", re.I), ("MONTHLY", 3)),
    (re.compile(r"\bmonthly\b|\beach\s+month\b|\bonce\s+a\s+month\b", re.I), ("MONTHLY", 1)),
    (re.compile(r"\bweekly\b|\beach\s+week\b", re.I), ("WEEKLY", 1)),
]  # fmt: skip


@dataclass(frozen=True)
class Recurrence:
    freq: str  # RFC 5545 FREQ: WEEKLY | MONTHLY | YEARLY
    interval: int

    @property
    def rrule(self) -> str:
        return f"FREQ={self.freq}" + (f";INTERVAL={self.interval}" if self.interval > 1 else "")

    @property
    def label(self) -> str:
        unit = {"WEEKLY": "week", "MONTHLY": "month", "YEARLY": "year"}[self.freq]
        if self.freq == "MONTHLY" and self.interval % 12 == 0:
            unit, n = "year", self.interval // 12
        else:
            n = self.interval
        return f"every {unit}" if n == 1 else f"every {n} {unit}s"


def _normalise(freq: str, n: int) -> Recurrence:
    if freq == "MONTHLY" and n % 12 == 0:
        return Recurrence("YEARLY", n // 12)
    return Recurrence(freq, n)


def detect(*texts: str | None) -> Recurrence | None:
    """The one recurrence these texts state, or None (none stated, or more than one)."""
    found: set[Recurrence] = set()
    for text in filter(None, texts):
        for m in _EVERY.finditer(text):
            raw, unit = (m.group(1) or "1").lower(), m.group(2).lower()
            n = int(raw) if raw.isdigit() else NUMBERS.get(raw)
            if n is None or n < 1:
                continue
            if unit == "quarter":
                found.add(_normalise("MONTHLY", 3 * n))
            elif unit == "month":
                found.add(_normalise("MONTHLY", n))
            elif unit == "year":
                found.add(Recurrence("YEARLY", n))
            else:
                found.add(Recurrence("WEEKLY", n))
        for pattern, (freq, n) in _WORDS:
            if pattern.search(text):
                found.add(_normalise(freq, n))
    return found.pop() if len(found) == 1 else None
