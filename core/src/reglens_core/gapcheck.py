"""Policy gap check: which RBI requirements a pasted policy seems to cover, partly cover or
miss. A first pass that compares meaning, not an audit.

Requirements are RBI's own words: the paragraphs in force on the date, for one topic and
business type, that state a duty ("shall", "must", or a list item under such a paragraph),
minus definitions. Each is embedded as a query; the policy is split into passages embedded
as documents; a requirement's score is its best passage's cosine similarity.

Calibrated on the NBFC KYC direction (Dec 2026, bge-small): a short hand-written policy
scored 0.76-0.87 on the nine requirements it really covers, while everything else scored a
median 0.59 (p90 0.66, p99 0.75); exact copies score 0.82-0.96. Hence COVERED >= 0.76,
PARTLY >= 0.70. Mentioning a requirement isn't meeting it, and the UI says so.

The policy text is never stored, logged or sent to an LLM: it is embedded in memory and
dropped. Requirement embeddings are cached per process, since the same paragraphs come
up again and again.
"""

import re
from collections.abc import Sequence
from dataclasses import dataclass, field
from datetime import date

import numpy as np
from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session

from reglens_core.db.in_force import document_in_force
from reglens_core.db.models import Document, Paragraph
from reglens_core.retrieval.models import BGE_QUERY_PREFIX, Embedder

COVERED = 0.76
PARTLY = 0.70
MAX_POLICY_CHARS = 60_000
MAX_PASSAGES = 400
MAX_REQUIREMENTS = 1_500

_DUTY = re.compile(r"\b(shall|must|is required to|are required to)\b", re.I)
_PARENT = re.compile(r"^(.*)\([^()]*\)$")  # "47(1)" -> "47", "5(1)(ii)" -> "5(1)"
_DEFINITIONS = re.compile(r"\bdefinitions?\b", re.I)
_cache: dict[tuple[str, int], np.ndarray] = {}  # float32: ~1.5 KB a requirement


@dataclass
class Requirement:
    paragraph_id: int
    document_id: int
    document_title: str
    ref_no: str | None
    para_no: str
    chapter: str | None
    text: str


@dataclass
class Finding:
    requirement: Requirement
    status: str  # covered | partly | missing
    score: float
    passage: str | None  # the closest passage of the policy


@dataclass
class GapReport:
    findings: list[Finding] = field(default_factory=list)
    passages: int = 0

    def count(self, status: str) -> int:
        return sum(1 for f in self.findings if f.status == status)


def requirements(
    s: Session, topic: str, business_type: str | None, as_of: date
) -> list[Requirement]:
    q = (
        select(Paragraph, Document.title, Document.ref_no)
        .join(Document, Document.id == Paragraph.document_id)
        .where(
            Document.topics.contains([topic]),
            document_in_force(as_of),
            Paragraph.effective_from <= as_of,
            or_(Paragraph.effective_to.is_(None), Paragraph.effective_to > as_of),
            Paragraph.is_table.is_(False),
        )
        .order_by(Document.id, Paragraph.position)
    )
    if business_type:
        q = q.where(
            or_(
                Document.applies_to.overlap([business_type]),
                func.cardinality(Document.applies_to) == 0,
            )
        )
    rows = s.execute(q).all()
    with_duty = {(p.document_id, p.para_no) for p, _, _ in rows if _DUTY.search(p.text)}
    out = []
    for p, title, ref in rows:
        if p.para_no.startswith("preamble") or len(p.text) < 50:
            continue
        if _DEFINITIONS.search(p.heading_path or ""):
            continue
        parent = _PARENT.match(p.para_no)
        if _DUTY.search(p.text) or (parent and (p.document_id, parent.group(1)) in with_duty):
            chapter = (p.heading_path or "").split(" > ")[0] or None
            out.append(Requirement(p.id, p.document_id, title, ref, p.para_no, chapter, p.text))
    return out[:MAX_REQUIREMENTS]


def passages(policy: str) -> list[str]:
    """Lines and paragraphs of the policy, long ones cut into overlapping 60-word windows."""
    out: list[str] = []
    for block in re.split(r"\n\s*\n|\n", policy[:MAX_POLICY_CHARS]):
        words = block.split()
        for start in range(0, max(len(words), 1), 45):
            piece = " ".join(words[start : start + 60])
            if len(piece.split()) >= 6:
                out.append(piece)
    return out[:MAX_PASSAGES]


def _unit(rows: Sequence[Sequence[float]]) -> np.ndarray:
    m = np.asarray(rows, dtype=np.float32)
    return m / np.maximum(np.linalg.norm(m, axis=1, keepdims=True), 1e-12)


def _requirement_vectors(embedder: Embedder, reqs: list[Requirement]) -> np.ndarray:
    version = getattr(embedder, "version", "embedder")
    missing = [r for r in reqs if (version, r.paragraph_id) not in _cache]
    if missing:
        prefix = BGE_QUERY_PREFIX if "bge" in str(version).lower() else ""
        for r, v in zip(missing, embedder.embed_documents([prefix + r.text for r in missing]),
                        strict=True):  # fmt: skip
            _cache[(version, r.paragraph_id)] = np.asarray(v, dtype=np.float32)
    return _unit([_cache[(version, r.paragraph_id)] for r in reqs])


def check(
    s: Session,
    embedder: Embedder,
    policy: str,
    topic: str,
    business_type: str | None,
    as_of: date,
) -> GapReport:
    reqs = requirements(s, topic, business_type, as_of)
    parts = passages(policy)
    report = GapReport(passages=len(parts))
    if not reqs or not parts:
        return report
    sims = _requirement_vectors(embedder, reqs) @ _unit(embedder.embed_documents(parts)).T
    for r, row in zip(reqs, sims, strict=True):
        best_i = int(row.argmax())
        best = float(row[best_i])
        status = "covered" if best >= COVERED else "partly" if best >= PARTLY else "missing"
        report.findings.append(
            Finding(r, status, round(best, 3), parts[best_i] if status != "missing" else None)
        )
    return report


def warm(embedder: Embedder, reqs: list[Requirement]) -> None:
    """Embed and cache these requirements now (the page calls this when a topic is picked)."""
    if reqs:
        _requirement_vectors(embedder, reqs)
