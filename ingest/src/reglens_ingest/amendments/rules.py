"""Rule-based amendment extraction from an amending circular's text.

Real RBI wording is prose, not a template. From DOR.AML.REC.66 (4 Jan 2024):

  "...the definition of PEPs is provided in sub-clause (xvii) of clause (a) of Section 3 of
   the MD on KYC. ... it has been decided to include the definition of PEPs as an
   explanation to Section 41 of the Master Direction as under: '...'"
  "Consequently, the sub-clause (xvii) of clause (a) of Section 3 ... has been removed."

and from the 2025 amendment directions:

  "(i) In paragraph 1, the following words shall be inserted after sub-para 1(b), namely:
   '1(c) The Frequently Asked Questions (FAQs) on KYC may be accessed ...'"
  "(ii) In paragraph 11, after the word 'disadvantaged', the following words shall be
   inserted, namely: '...'"

The rules:
1. split into items: a list marker such as "(ii)" or "3." starts one; line breaks inside an
   item (links in the HTML) are joined;
2. find paragraph references and normalise them: "sub-clause (xvii) of clause (a) of
   Section 3" -> "3(a)(xvii)". References to laws ("section 12A of the WMD Act") are skipped;
3. find action verbs: removed/deleted/omitted -> delete, substituted/replaced -> substitute,
   inserted/added/included -> insert, amended/modified/revised -> amend;
4. pair each verb with the NEAREST reference. A sentence often names the old location and
   the new one; the verb belongs to the one next to it;
5. "inserted after paragraph X": X is an anchor. If the quoted new text numbers itself
   ("1(c) The ..."), that number is the target; otherwise confidence drops for review;
6. "the following words shall be inserted/substituted" (no new number): an edit inside the
   paragraph, so action "amend" with no replacement text (approving needs the full wording);
7. effective date: "with effect from <date>", else the circular's date.

Everything found here goes to the review queue; nothing is applied automatically.
"""

import re
from dataclasses import dataclass
from datetime import date, datetime

_CLAUSE_WORDS = r"(?:sub-?clauses?|clauses?|items?|sub-?paragraphs?|sub-?paras?|provisos?)"
_LABEL = r"\(?\s*(?:[ivxlc]{1,7}|[a-z]{1,2}|\d{1,3})\s*\)?"
REF = re.compile(
    rf"(?P<clauses>(?:{_CLAUSE_WORDS}\s*{_LABEL}\s*,?\s*of\s+(?:the\s+)?)*)"
    r"(?P<kind>paragraphs?|paras?|sections?)\.?\s*"
    r"(?P<num>\d{1,3}[A-Z]{0,2}(?:\.\d{1,3}[A-Z]?)*(?:\s*\(\s*[a-z0-9]{1,6}\s*\))*)"
    r"(?![A-Za-z0-9])",
    re.I,
)
_CLAUSE_LABEL = re.compile(r"\(?\s*([ivxlc]{1,7}|[a-z]{1,2}|\d{1,3})\s*\)?\s*,?\s*of", re.I)

# "section 12A of the WMD Act", "sections 45JA, 45K and 45L of the Reserve Bank of India Act":
# sections of a law, not paragraphs of the direction being amended.
EXTERNAL_LAW = re.compile(
    r"^(?:(?!Directions?\b|Circulars?\b)[^.;]){0,80}?\b(?:of|under)\s+(?:the\s+)?"
    r"(?:(?!Directions?\b|Circulars?\b)[^.;]){0,90}?\b(?:Act|Rules|Regulations|Code|Ordinance)\b",
    re.I,
)

ACTIONS: list[tuple[str, re.Pattern[str]]] = [
    ("delete", re.compile(r"\b(?:removed|deleted|omitted|withdrawn|stand(?:s)? deleted)\b", re.I)),
    ("substitute", re.compile(r"\b(?:substituted|replaced)\b", re.I)),
    ("insert", re.compile(r"\b(?:inserted|added|include[ds]?|incorporated)\b", re.I)),
    ("amend", re.compile(r"\b(?:amended|modified|revised|changed)\b", re.I)),
]
EFFECT_FROM = re.compile(
    r"with effect from\s+(?P<d>(?:January|February|March|April|May|June|July|August|"
    r"September|October|November|December)\s+\d{1,2},\s+\d{4})",
    re.I,
)
# The quoted new wording after "as under:", "namely:-", ...
QUOTE_AFTER = re.compile(
    r"(?:as under|as follows|as given below|namely)\s*:?\s*-?\s*"
    r"[\"“‘']\s*(?P<q>.+?)\s*[\"”’']",
    re.I | re.S,
)
ANCHOR_BEFORE = re.compile(r"\b(?:after|before|below|above)\s+(?:the\s+)?$", re.I)
WORDS_EDIT = re.compile(r"\b(?:words?|expressions?|figures?|sentences?)\b", re.I)
LEADING_LABEL = re.compile(
    r"^\s*(?P<label>\d{1,3}[A-Z]{0,2}(?:\.\d{1,3})*(?:\([a-z0-9]{1,6}\))*)\s+[A-Z]"
)
_ITEM_BREAK = re.compile(r"\n(?=\s*(?:\((?:[ivxlc]{1,6}|[a-z])\)|\d{1,2}\.)\s)")
_SOFT_BREAK = re.compile(r"\s*\n\s*")
_SENTENCE = re.compile(r"(?<=[.;])\s+(?=(?:\d+\.\s)?[A-Z\"“])")


@dataclass(frozen=True)
class Candidate:
    target_para_no: str
    action: str
    evidence: str
    new_text: str | None
    effective_from: date | None
    confidence: float


def normalise_ref(m: re.Match[str]) -> str:
    """'sub-clause (xvii) of clause (a) of Section 3' -> '3(a)(xvii)'."""
    num = re.sub(r"\s+", "", m.group("num"))
    clauses = [c.lower() for c in _CLAUSE_LABEL.findall(m.group("clauses") or "")]
    return num + "".join(f"({c})" for c in reversed(clauses))


def _parse_date(text: str) -> date | None:
    try:
        return datetime.strptime(" ".join(text.split()), "%B %d, %Y").date()
    except ValueError:
        return None


def effective_date(text: str, issued_on: date | None) -> date | None:
    if m := EFFECT_FROM.search(text):
        return _parse_date(m.group("d")) or issued_on
    return issued_on


def items(text: str) -> list[str]:
    """List items: a marker such as '(ii)' or '3.' at a line start begins one. Line breaks
    inside an item (from links in the HTML) are joined."""
    return [_SOFT_BREAK.sub(" ", it).strip() for it in _ITEM_BREAK.split(text) if it.strip()]


def sentences(text: str) -> list[str]:
    return [x.strip() for it in items(text) for x in _SENTENCE.split(it) if x.strip()]


def _quoted(text: str) -> str | None:
    if q := QUOTE_AFTER.search(text):
        return " ".join(q.group("q").split()) or None
    return None


def extract(text: str, issued_on: date | None) -> list[Candidate]:
    when = effective_date(text, issued_on)
    out: list[Candidate] = []
    seen: set[tuple[str, str]] = set()
    for item in items(text):
        quoted = _quoted(item)  # the new wording, when the item quotes one
        for sent in (x.strip() for x in _SENTENCE.split(item) if x.strip()):
            refs = [
                (m.start(), m.end(), normalise_ref(m))
                for m in REF.finditer(sent)
                if not EXTERNAL_LAW.match(sent[m.end() : m.end() + 160])
            ]
            if not refs:
                continue
            for action, pattern in ACTIONS:
                for v in pattern.finditer(sent):
                    pos = v.start()
                    ref = min(refs, key=lambda r: min(abs(pos - r[0]), abs(pos - r[1])))
                    para, kind = ref[2], action
                    confidence = 0.85 if len(refs) == 1 else 0.7
                    new_text = quoted if kind != "delete" else None
                    is_anchor = bool(ANCHOR_BEFORE.search(sent[max(0, ref[0] - 25) : ref[0]]))
                    label = LEADING_LABEL.match(new_text) if new_text else None
                    words_edit = kind in ("insert", "substitute") and bool(
                        WORDS_EDIT.search(sent[max(0, pos - 80) : pos])
                    )
                    if kind == "insert" and label:
                        # the new text numbers itself: "1(c) The ..." / "38(a)(iia) ..."
                        para = label.group("label")
                    elif words_edit:
                        # only some words change inside the paragraph: keep them as evidence;
                        # approving needs the full new wording, which the reviewer supplies
                        kind, new_text = "amend", None
                        para = _enclosing(sent, refs, para)
                    elif is_anchor:
                        confidence = 0.5  # sits next to the anchor: the reviewer sets it
                    key = (para, kind)
                    if key in seen:
                        continue
                    seen.add(key)
                    evidence = sent if not new_text else f"{sent} {new_text}"
                    out.append(Candidate(para, kind, evidence[:1000], new_text, when, confidence))
    # A ref that got "amend" and also a more specific action: keep the specific one.
    specific = {c.target_para_no for c in out if c.action != "amend"}
    return [c for c in out if c.action != "amend" or c.target_para_no not in specific]


def _enclosing(sent: str, refs: list[tuple[int, int, str]], default: str) -> str:
    """'In paragraph 11, after the word X, the following words shall be inserted': the
    paragraph being edited is the one introduced by 'In paragraph ...'."""
    for start, _, para in refs:
        if re.search(r"\bin\s+(?:the\s+)?$", sent[max(0, start - 10) : start], re.I):
            return para
    return default


AMENDMENT_CUES = re.compile(
    r"\b(?:amend|substitut|replac|insert|delet|omit|remov|includ|add(?:ed)?)\w*\b", re.I
)


def needs_llm(text: str, found: list[Candidate]) -> bool:
    """Amendment-sounding text where the rules found no usable reference."""
    return (
        not found
        and bool(AMENDMENT_CUES.search(text))
        and bool(re.search(r"\b(?:paragraph|para|section|clause|annex)\b", text, re.I))
    )
