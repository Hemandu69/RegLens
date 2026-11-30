"""Rule-based obligation finder for RBI directions.

An obligation is a sentence that binds someone: "shall", "must", "is required to". The rules
pick out those sentences and guess who is bound and by when. They don't try to be clever:
everything they find goes to the review queue, and the optional LLM pass (llm.py) only
rewrites the action into a short tracker line.

Not obligations, and skipped:
- definitions ("'Customer' means ...", "shall mean", "shall include", "shall be deemed");
- duties of government bodies (the Central Government, FIU-IND, UAPA Nodal Officers, other
  regulators), which a fintech can't act on.
"""

import re
from dataclasses import dataclass, field

from reglens_core.db.vocab import BusinessType

MODAL = re.compile(
    r"\b(shall|must|is required to|are required to|is mandatory|are mandatory|"
    r"is obligated to|are obligated to)\b",
    re.I,
)
NOT_A_DUTY = re.compile(
    r"\bshall\s+(?:mean|include|be\s+deemed|have\s+the\s+(?:same\s+)?meaning|be\s+construed|"
    r"apply\s+mutatis|come\s+into\s+(?:force|effect)|stand\s+(?:repealed|withdrawn)|"
    r"be\s+(?:called|known\s+as|referred\s+to\s+as|effective)|"
    r"not\s+be\s+(?:required|necessary|mandatory)|"
    r"not\s+apply|(?:also\s+)?apply\s+to|bear\s+the\s+meanings?)\b",
    re.I,
)
DEFINITION = re.compile(
    r"^\W{0,3}[\"“‘'][^\"”’']{1,120}[\"”’']\s+(?:means|includes|shall mean)\b", re.I
)

DEFINITIONS_HEADING = re.compile(r"\bdefinitions?\b", re.I)

# Bodies whose duties aren't the regulated entity's. Matched against the sentence's subject.
OTHER_ACTORS = re.compile(
    r"\b(central government|state government|government of india|ministry|fiu-ind|"
    r"financial intelligence unit|nodal officer|cno\b|uapa nodal|registrar|regulators?\b|"
    r"reserve bank|rbi\b|ckycr\b|central kyc records registry|sebi|irdai|pfrda|"
    r"law enforcement|court|tribunal|director,? fiu)",
    re.I,
)

ACTORS: tuple[tuple[re.Pattern[str], str, tuple[str, ...]], ...] = (
    (re.compile(r"\bpayment aggregators?\b|\bpas?\b(?=\s+shall)", re.I), "Payment aggregators",
     (BusinessType.PAYMENT_AGGREGATOR.value,)),
    (re.compile(r"\bppi issuers?\b|\bissuers? of ppis?\b", re.I), "PPI issuers",
     (BusinessType.PPI_ISSUER.value,)),
    (re.compile(r"\b(lenders?|nbfcs?|lending service providers?|lsps?)\b", re.I),
     "Lenders", (BusinessType.DIGITAL_LENDER.value,)),
    # "non-bank entity" is the opposite of a bank: the lookbehinds stop "bank" matching there.
    (re.compile(r"(?<!non-)(?<!non )\b(banks?|bank's)\b", re.I), "Banks",
     (BusinessType.BANK.value,)),
    (re.compile(r"\b(res?|regulated entit(?:y|ies)|reporting entit(?:y|ies))\b", re.I),
     "Regulated entities", ()),
)  # fmt: skip
DEFAULT_ACTOR = "Regulated entities"

NUM = r"(?:\d+|one|two|three|four|five|six|seven|eight|nine|ten|twelve|fifteen|thirty|sixty|ninety)"
UNIT = r"(?:working\s+)?(?:days?|weeks?|months?|years?|hours?)"
DEADLINE = re.compile(
    rf"\b(?:within\s+(?:a\s+period\s+of\s+)?{NUM}\s+{UNIT}(?:\s+(?:of|from|after)\s+[^,.;]{{1,50}})?"
    rf"|(?:not|no)\s+later\s+than\s+[^,.;]{{1,60}}"
    rf"|at\s+least\s+once\s+(?:in\s+)?every\s+{NUM}\s+{UNIT}"
    rf"|(?:immediately|forthwith|without\s+delay)"
    rf"|on\s+or\s+before\s+[^,.;]{{1,40}})",
    re.I,
)
# Splits sentences without breaking "i.e.", "Rs. 50", "No. 5", "e.g." or "(a)".
SENTENCE = re.compile(
    r"(?<!\bi\.e)(?<!\be\.g)(?<!\bRs)(?<!\bNo)(?<!\bviz)(?<=[.;])\s+(?=[A-Z(\"“])"
)


@dataclass
class Found:
    actor: str
    action: str  # the binding sentences, in the paragraph's own words
    deadline_text: str | None
    applies_to: list[str] = field(default_factory=list)
    skipped: str | None = None  # why it isn't one, when the paragraph was looked at


def sentences(text: str) -> list[str]:
    flat = " ".join(text.split())
    return [s.strip() for s in SENTENCE.split(flat) if s.strip()]


def _subject(sentence: str) -> str:
    m = MODAL.search(sentence)
    return sentence[: m.start()] if m else ""


def actor_of(subject: str) -> tuple[str, tuple[str, ...]]:
    # Only the start of the subject names who is bound: in "Aadhaar number ... to a bank or
    # to a RE shall be ..." the bank is an object, not the actor.
    head = " ".join(subject.split()[:5])
    for pattern, name, types in ACTORS:
        if pattern.search(head):
            return name, types
    # Passive voice ("CDD shall be carried out", "records shall be preserved") binds the RE.
    return DEFAULT_ACTOR, ()


def find(text: str, heading_path: str | None = None) -> Found | None:
    """The obligation in one paragraph, or None if it binds no one we track."""
    flat = " ".join(text.split())
    if DEFINITION.search(flat) or (heading_path and DEFINITIONS_HEADING.search(heading_path)):
        return Found(DEFAULT_ACTOR, "", None, skipped="definition")
    binding = [s for s in sentences(flat) if MODAL.search(s) and not NOT_A_DUTY.search(s)]
    if not binding:
        return None
    ours = [s for s in binding if not OTHER_ACTORS.search(_subject(s))]
    if not ours:
        return Found(DEFAULT_ACTOR, "", None, skipped="binds a government body or other regulator")

    actors: list[str] = []
    applies: set[str] = set()
    for s in ours:
        name, types = actor_of(_subject(s))
        if name not in actors:
            actors.append(name)
        applies.update(types)
    # "Regulated entities" covers everyone, so a sector-specific list only applies when no
    # sentence binds all regulated entities.
    applies_to = [] if DEFAULT_ACTOR in actors else sorted(applies)
    deadline = next((m.group(0) for s in ours if (m := DEADLINE.search(s))), None)
    action = " ".join(ours)
    if len(action) > 900:
        action = action[:897].rsplit(" ", 1)[0] + "…"
    return Found("; ".join(actors), action, deadline, applies_to)
