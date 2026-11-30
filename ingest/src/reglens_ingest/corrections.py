"""Facts about documents that the RBI pages don't state in a form the importer can read.

RBI repeals whole directions in a separate notification, and its newer directions are
PDF-only, so their date and who they bind isn't on the page. Each correction names a
document by its official RBI URL (stable across databases, unlike ids) and says what is
true about it. The daily job applies them, so a fix lands in every database by itself:
run `reglens-ingest apply-corrections` to apply them now.

Applying is idempotent. A correction never deletes anything: a repealed document keeps
its paragraphs for questions about earlier dates; search and the queues skip it after
`withdrawn_on`.
"""

import logging
from dataclasses import dataclass, field
from datetime import date

from sqlalchemy import func, select
from sqlalchemy.orm import Session, sessionmaker

from reglens_core.db.models import Document
from reglens_core.db.vocab import BusinessType as B
from reglens_core.db.vocab import Topic

log = logging.getLogger(__name__)

MD = "https://www.rbi.org.in/Scripts/BS_ViewMasDirections.aspx?id="
NOTE = "https://www.rbi.org.in/Scripts/NotificationUser.aspx?Id="


@dataclass(frozen=True)
class Correction:
    url: str
    why: str
    withdrawn_on: date | None = None
    issued_on: date | None = None
    topics: tuple[str, ...] | None = None
    applies_to: tuple[str, ...] | None = None  # set means confirmed by a person (us, here)
    track: bool = False  # import the page if this database doesn't hold it yet


# RBI/2025-26/101 (28 Nov 2025) repealed the 2016 KYC Master Direction "as updated from time
# to time", with immediate effect, and replaced it with one KYC direction per kind of
# regulated entity. The circulars that amended the 2016 direction go with it.
KYC_2016_REPEALED = date(2025, 11, 28)
_KYC_2016 = "repealed by RBI/2025-26/101 with the 2016 KYC Master Direction"
_KYC_2016_AMENDMENTS = [
    "11565", "11783", "11873", "12042", "12060", "12089",
    "12497", "12498", "12549", "12593", "12746", "12866", "12893",
]  # fmt: skip

CORRECTIONS: list[Correction] = [
    Correction(
        MD + "11566",
        "Master Direction - KYC Direction, 2016: repealed by RBI/2025-26/101",
        withdrawn_on=KYC_2016_REPEALED,
    ),
    *[
        Correction(NOTE + n + "&Mode=0", _KYC_2016, withdrawn_on=KYC_2016_REPEALED)
        for n in _KYC_2016_AMENDMENTS
    ],
    # The replacements RegLens's four business types need. RBI tells payment system
    # operators (payment aggregators, non-bank PPI issuers) to read KYC references as the
    # Commercial Banks direction. Other entity-wise KYC directions (small finance, payments,
    # regional rural, local area and co-operative banks, AIFIs, ARCs) are not covered yet.
    Correction(
        MD + "13141",
        "Commercial Banks - KYC Directions, 2025 (replaces the 2016 direction for banks, "
        "and for payment system operators by RBI's instruction)",
        issued_on=KYC_2016_REPEALED,
        topics=(Topic.KYC.value,),
        applies_to=(B.BANK.value, B.PAYMENT_AGGREGATOR.value, B.PPI_ISSUER.value),
        track=True,
    ),
    Correction(
        MD + "12943",
        "NBFC - KYC Directions, 2025 (replaces the 2016 direction for NBFCs)",
        issued_on=KYC_2016_REPEALED,
        topics=(Topic.KYC.value,),
        applies_to=(B.DIGITAL_LENDER.value,),
        track=True,
    ),
]


@dataclass
class CorrectionStats:
    applied: list[str] = field(default_factory=list)
    to_import: list[str] = field(default_factory=list)


def _find(s: Session, url: str) -> Document | None:
    return s.scalars(select(Document).where(func.lower(Document.url) == url.lower())).first()


def apply_corrections(
    factory: sessionmaker[Session], corrections: list[Correction] | None = None
) -> CorrectionStats:
    """Apply what differs; list tracked documents this database doesn't hold yet."""
    stats = CorrectionStats()
    with factory.begin() as s:
        for c in corrections if corrections is not None else CORRECTIONS:
            doc = _find(s, c.url)
            if doc is None:
                if c.track:
                    stats.to_import.append(c.url)
                continue
            changed = []
            if c.withdrawn_on and doc.withdrawn_on != c.withdrawn_on:
                doc.withdrawn_on = c.withdrawn_on
                changed.append(f"withdrawn {c.withdrawn_on}")
            if c.issued_on and doc.issued_on != c.issued_on:
                doc.issued_on = c.issued_on
                changed.append(f"issued {c.issued_on}")
            if c.topics is not None and sorted(doc.topics) != sorted(c.topics):
                doc.topics = list(c.topics)
                changed.append(f"topics {list(c.topics)}")
            if c.applies_to is not None and (
                sorted(doc.applies_to) != sorted(c.applies_to) or not doc.applies_to_confirmed
            ):
                doc.applies_to = list(c.applies_to)
                doc.applies_to_confirmed = True
                changed.append(f"applies to {list(c.applies_to)}")
            if changed:
                stats.applied.append(f"[{doc.id}] {c.why}: {', '.join(changed)}")
    for line in stats.applied:
        log.info("correction: %s", line)
    return stats


def correct_and_track(factory, client, data_dir) -> dict[str, list[str]]:  # type: ignore[no-untyped-def]
    """Apply corrections, import tracked documents this database lacks, then apply again
    so the new documents get their dates and scope. Their PDFs may still need a manual
    download (rbidocs refuses automated ones): see `reglens-ingest needs-files`."""
    from reglens_ingest.importer import import_urls

    first = apply_corrections(factory)
    if first.to_import:
        import_urls(factory, client, data_dir, first.to_import, download_pdfs=True)
    second = apply_corrections(factory)
    return {"applied": first.applied + second.applied, "imported": first.to_import}
