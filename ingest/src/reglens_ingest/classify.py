"""First-pass guesses for document type and MVP topic from the title and body.

These are hints for triage only. `applies_to` (business types) is never guessed here: it is
confirmed by hand for MVP documents (documents.applies_to_confirmed).
"""

import re

from reglens_core.db.vocab import DocumentType, Topic

TOPIC_PATTERNS: dict[Topic, re.Pattern[str]] = {
    Topic.KYC: re.compile(r"\bknow your customer\b|\bkyc\b|\banti[- ]money laundering\b", re.I),
    Topic.DIGITAL_LENDING: re.compile(
        r"\bdigital lending\b|\blending service providers?\b|\bdefault loss guarantee\b", re.I
    ),
    Topic.PAYMENT_AGGREGATORS: re.compile(r"\bpayment (aggregators?|gateways?)\b", re.I),
    Topic.PPI: re.compile(r"\bprepaid payment instruments?\b|\bPPIs?\b"),
    # Narrow on purpose: these words are common, and a topic makes the importer parse it.
    Topic.CONDUCT: re.compile(
        r"\bresponsible business conduct\b|\bfair practices? code\b|\bkey fact statement\b", re.I
    ),
    Topic.OUTSOURCING: re.compile(r"\bmanaging risks? in outsourcing\b", re.I),
    Topic.FRAUD: re.compile(r"\bfraud risk management\b", re.I),
}


def guess_topics(*texts: str | None) -> list[str]:
    haystack = "\n".join(t for t in texts if t)
    return [topic.value for topic, pattern in TOPIC_PATTERNS.items() if pattern.search(haystack)]


def guess_doc_type(title: str) -> str:
    t = title.lower()
    # "Amendment to the Master Direction on KYC", "... KYC) Second Amendment Directions, 2026":
    # these change a direction; they aren't one. Matters for working out amendment targets.
    if re.search(r"\bamendments?\b", t):
        return DocumentType.NOTIFICATION.value
    if "master circular" in t:
        return DocumentType.MASTER_CIRCULAR.value
    if "master direction" in t or re.search(r"\bdirections?,?\s+\d{4}\b", t):
        return DocumentType.MASTER_DIRECTION.value
    if "press release" in t:
        return DocumentType.PRESS_RELEASE.value
    return DocumentType.NOTIFICATION.value
