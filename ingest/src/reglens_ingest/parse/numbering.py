"""Recognise RBI paragraph labels: CHAPTER IV, Part II, Annex I, 5.2.1, (a), (iv), (A), (3)."""

import re
from dataclasses import dataclass

ROMAN = re.compile(r"^(?=[ivxlc])(c{0,3})(xc|xl|l?x{0,3})(ix|iv|v?i{0,3})$")

STRUCTURAL = re.compile(
    r"^(?P<kind>chapter|part|annex(?:ure)?|appendix|schedule)\b\.?\s*"
    r"(?P<num>[IVXLC]+\b|\d+\b|[A-Z]\b)?\s*[.:\-–—]?\s*(?P<title>.*)$",
    re.IGNORECASE,
)
# "5.", "5.2", "5.2.1", "5.2.1." or "5)". A bare "5" must have "." or ")" after it, so that
# "100 per cent" or a year isn't taken for a paragraph number.
# "5.", "5.2", "5.2.1", "5.2.1.", "5)" and inserted paragraphs "33A.", "38A.1". A bare "5"
# must have "." or ")" after it, so "100 per cent" or a year isn't taken for a number.
DECIMAL = re.compile(
    r"^(?P<num>\d{1,3}[A-Z]?(?:\.\d{1,3}[A-Z]?)+)\.?\s+(?P<rest>\S.*)?$"
    r"|^(?P<one>\d{1,3}[A-Z]?)[.)]\s*(?P<rest1>.*)$",
    re.S,
)
# Only accepted in headings: "A. Information requirements ..." (running text has "A. K. Sharma")
UPPER_DOT = re.compile(r"^(?P<label>[A-Z])\.\s+(?P<rest>\S.*)$", re.S)
PAREN = re.compile(r"^\((?P<label>[a-z]{1,2}|[ivxlc]{1,7}|[A-Z]|\d{1,3})\)\s*(?P<rest>.*)$", re.S)
# "iii. Authentication ..." / "a. Where the customer ...": a dot and a space (so "i.e." is safe)
DOT = re.compile(r"^(?P<label>[a-z]|[ivxlc]{1,7})\.\s+(?P<rest>\S.*)$", re.S)
# Typo-tolerant: "xi �Group� - ..." (no dot) inside a dotted definitions list
BARE_ROMAN_QUOTE = re.compile(r"^(?P<label>[ivxlc]{1,7})\s+(?P<rest>[“‘\"'].*)$", re.S)
CLOSE_PAREN = re.compile(r"^(?P<label>[a-z]|[ivxlc]{1,7})\)\s+(?P<rest>.*)$", re.S)


@dataclass(frozen=True)
class Label:
    kind: str  # decimal | alpha | roman | upper | num
    label: str
    rest: str
    style: str = "paren"  # paren "(a)" | dot "a." | close "a)" -- different styles nest


@dataclass(frozen=True)
class Structural:
    kind: str  # chapter | part | annex
    number: str | None
    title: str

    @property
    def display(self) -> str:
        name = {"chapter": "Chapter", "part": "Part", "annex": "Annex"}[self.kind]
        head = f"{name} {self.number}" if self.number else name
        return f"{head}: {self.title}" if self.title else head

    @property
    def prefix(self) -> str:
        name = {"chapter": "Chapter", "part": "Part", "annex": "Annex"}[self.kind]
        return f"{name} {self.number}" if self.number else name


def is_roman(s: str) -> bool:
    return bool(ROMAN.match(s))


def parse_structural(text: str) -> Structural | None:
    m = STRUCTURAL.match(text.strip())
    if not m:
        return None
    kind = m.group("kind").lower()
    kind = "annex" if kind.startswith(("annex", "appendix", "schedule")) else kind
    num = m.group("num")
    title = m.group("title").strip(" .:-–—")
    # "Part of the ..." in running text is not a heading: require a number or a short title.
    if num is None and kind != "annex":
        return None
    if num is None and len(title) > 80:
        return None
    if kind == "annex" and m.group("kind").lower() == "appendix" and not num:
        num = None
    return Structural(kind, num.upper() if num and not num.isdigit() else num, title)


def classify_paren(label: str) -> str:
    if label.isdigit():
        return "num"
    if label.isupper():
        return "upper"
    if is_roman(label):
        return "roman"  # may be re-read as alpha by the assembler, e.g. (i) after (h)
    return "alpha"


def parse_label(text: str) -> Label | None:
    t = text.lstrip()
    if m := PAREN.match(t):
        label = m.group("label")
        return Label(classify_paren(label), label, m.group("rest").strip(), "paren")
    if m := DECIMAL.match(t):
        if m.group("num"):
            return Label("decimal", m.group("num"), (m.group("rest") or "").strip())
        return Label("decimal", m.group("one"), (m.group("rest1") or "").strip())
    if m := DOT.match(t):
        label = m.group("label")
        return Label(classify_paren(label), label, m.group("rest").strip(), "dot")
    if (m := BARE_ROMAN_QUOTE.match(t)) and is_roman(m.group("label")):
        return Label("roman", m.group("label"), m.group("rest").strip(), "dot")
    if m := CLOSE_PAREN.match(t):
        label = m.group("label")
        return Label(classify_paren(label), label, m.group("rest").strip(), "close")
    return None


def parse_heading_label(text: str) -> Label | None:
    if label := parse_label(text):
        return label
    if m := UPPER_DOT.match(text.strip()):
        return Label("upper", m.group("label"), m.group("rest").strip(), "dot")
    return None


def list_label(list_type: str | None, index: int) -> tuple[str, str]:
    """Label for the index-th (1-based) item of an HTML <ol type=...>."""
    if list_type == "a":
        return "alpha", _letters(index)
    if list_type == "A":
        return "upper", _letters(index).upper()
    if list_type in ("i", "I"):
        r = to_roman(index)
        return ("roman", r) if list_type == "i" else ("upper", r.upper())
    return "num", str(index)


def _letters(n: int) -> str:
    out = ""
    while n:
        n, rem = divmod(n - 1, 26)
        out = chr(ord("a") + rem) + out
    return out


def to_roman(n: int) -> str:
    vals = [(100, "c"), (90, "xc"), (50, "l"), (40, "xl"), (10, "x"), (9, "ix"), (5, "v"),
            (4, "iv"), (1, "i")]  # fmt: skip
    out = ""
    for v, s in vals:
        while n >= v:
            out += s
            n -= v
    return out


def previous_letter(label: str) -> str | None:
    if len(label) == 1 and "b" <= label <= "z":
        return chr(ord(label) - 1)
    return None
