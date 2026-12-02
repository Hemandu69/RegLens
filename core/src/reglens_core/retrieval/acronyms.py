"""Abbreviations a direction defines, so a clause that only says "SCN" can be found by a
question that says "show cause notice".

RBI writes the full name once, with the abbreviation in brackets ("Show Cause Notice (SCN)",
"Key Facts Statement (KFS)", "Video based Customer Identification Process (V-CIP)") and
the abbreviation alone after that. Each definition is accepted only if the abbreviation's
letters match the initials of the words before it, so ordinary brackets ("(a)", "(Rs 50,000)")
never count.
"""

import re
from collections.abc import Iterable

_DEF = re.compile(r"((?:[A-Za-z][\w'’-]*\s+){1,10}?)\(\s*([A-Z][A-Za-z0-9&-]{1,11})\s*\)")
_SMALL = {"of", "and", "the", "for", "in", "to", "on", "&", "a", "an", "by", "under", "with"}
MAX_PER_CHUNK = 3
# Spell out only abbreviations a direction uses sparingly. Everyday ones (REs, KYC) appear in
# hundreds of paragraphs: questions use them as written, and expanding them everywhere only
# adds noise to the embeddings (measured: vector Recall@5 fell 80.6% -> 75.7%).
MAX_SHARE = 0.05
MIN_COUNT_LIMIT = 8


def _initials_match(words: list[str], abbr: str) -> str | None:
    """The shortest run of trailing words whose initials spell the abbreviation, if any."""
    letters = re.sub(
        r"[^A-Za-z]",
        "",
        abbr.removesuffix("s") if abbr.endswith("s") and abbr[:-1].isupper() else abbr,
    ).lower()
    if len(letters) < 2:
        return None
    for start in range(len(words) - 1, -1, -1):
        run = words[start:]
        significant = [w for w in run if w.lower() not in _SMALL]
        initials = "".join(w[0] for w in significant).lower()
        # Hyphenated words may give more than one letter: Video-based -> v, b.
        spelled = "".join(
            "".join(part[0] for part in w.split("-") if part) for w in significant
        ).lower()
        # Only the capitalised words: "Video based Customer Identification Process" -> vcip.
        capitals = "".join(w[0] for w in run if w[0].isupper()).lower()
        if letters in (initials, spelled, capitals) and run[0].lower() not in _SMALL:
            return " ".join(run)
    return None


def find_definitions(texts: Iterable[str]) -> dict[str, str]:
    """{abbreviation: full name} defined anywhere in these texts (first definition wins)."""
    out: dict[str, str] = {}
    for text in texts:
        for m in _DEF.finditer(text):
            abbr = m.group(2)
            if abbr in out or abbr.isdigit():
                continue
            words = re.findall(r"[A-Za-z][\w'’-]*", m.group(1))
            full = _initials_match(words, abbr)
            if full:
                out[abbr] = full.strip("'’")
    return out


def rare(definitions: dict[str, str], texts: list[str]) -> dict[str, str]:
    """Keep the abbreviations used in at most MAX_SHARE of these paragraphs (or a few)."""
    limit = max(MIN_COUNT_LIMIT, int(len(texts) * MAX_SHARE))
    out = {}
    for abbr, full in definitions.items():
        pattern = re.compile(rf"(?<![\w-]){re.escape(abbr)}(?![\w-])")
        if sum(1 for t in texts if pattern.search(t)) <= limit:
            out[abbr] = full
    return out


def expansions(text: str, definitions: dict[str, str]) -> str | None:
    """'Abbreviations: SCN = Show Cause Notice; ...' for those used here but not spelled out."""
    found = []
    lowered = text.lower()
    for abbr, full in definitions.items():
        if full.lower() in lowered:
            continue
        if re.search(rf"(?<![\w-]){re.escape(abbr)}(?![\w-])", text):
            found.append(f"{abbr} = {full}")
        if len(found) >= MAX_PER_CHUNK:
            break
    return "Abbreviations: " + "; ".join(found) if found else None
