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
from datetime import UTC, date, datetime

from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session, sessionmaker

from reglens_core.db.models import Amendment, Document, Obligation, Paragraph
from reglens_core.db.vocab import BusinessType as B
from reglens_core.db.vocab import ReviewStatus, Topic

log = logging.getLogger(__name__)

MD = "https://www.rbi.org.in/Scripts/BS_ViewMasDirections.aspx?id="
NOTE = "https://www.rbi.org.in/Scripts/NotificationUser.aspx?Id="


@dataclass(frozen=True)
class Correction:
    url: str
    why: str
    withdrawn_on: date | None = None
    issued_on: date | None = None
    ref_no: str | None = None  # when the page didn't yield it
    topics: tuple[str, ...] | None = None
    applies_to: tuple[str, ...] | None = None  # set means confirmed by a person (us, here)
    track: bool = False  # import the page if this database doesn't hold it yet
    # Re-parse once if last parsed before this moment (a parser fix that changes its
    # numbering), but only while none of its work has been reviewed.
    reparse_if_parsed_before: datetime | None = None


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
        # Parsed before the definitions fix (30 Nov 2026): "(ii) 'Act' and 'Rules' mean ..."
        # was read as a heading, so definitions went missing and 22 numbers were duplicated.
        reparse_if_parsed_before=datetime(2026, 11, 30, 20, 0, tzinfo=UTC),
    ),
    # RBI/2025-26/100 (28 Nov 2025) withdrew 9,445 circulars into 244 entity-wise Master
    # Directions; item 43 of its Annex is the Digital Lending Directions, 2025. Digital
    # lending now sits in Chapter III of each kind of lender's Credit Facilities Directions.
    Correction(
        NOTE + "12848&Mode=0",
        "Digital Lending Directions, 2025: withdrawn by RBI/2025-26/100 (Annex item 43)",
        withdrawn_on=KYC_2016_REPEALED,
    ),
    Correction(
        MD + "12957",
        "NBFC - Credit Facilities Directions, 2025 (digital lending is its Chapter III)",
        issued_on=KYC_2016_REPEALED,
        topics=(Topic.DIGITAL_LENDING.value,),
        applies_to=(B.DIGITAL_LENDER.value,),
        track=True,
    ),
    Correction(
        MD + "13156",
        "Commercial Banks - Credit Facilities Directions, 2025 (digital lending: Chapter III)",
        issued_on=KYC_2016_REPEALED,
        topics=(Topic.DIGITAL_LENDING.value,),
        applies_to=(B.BANK.value,),
        track=True,
    ),
    # More of what fintech compliance teams ask about (Dec 2026): fair conduct and Key Fact
    # Statements (which the digital lending chapters point to), outsourcing, and fraud.
    *[
        Correction(
            MD + page, why, topics=(topic.value,), applies_to=(who.value,), track=True, ref_no=ref
        )
        for page, why, topic, who, ref in [
            (
                "12942",
                "NBFC - Responsible Business Conduct Directions, 2025",
                Topic.CONDUCT,
                B.DIGITAL_LENDER,
                None,
            ),
            (
                "12941",
                "NBFC - Managing Risks in Outsourcing Directions, 2025",
                Topic.OUTSOURCING,
                B.DIGITAL_LENDER,
                None,
            ),
            (
                "13139",
                "Commercial Banks - Managing Risks in Outsourcing Directions, 2025",
                Topic.OUTSOURCING,
                B.BANK,
                None,
            ),
            # RBI's mixed-case "RBI/DoS/..." references weren't read at import (since fixed).
            (
                "13590",
                "NBFC - Fraud Risk Management Directions, 2026",
                Topic.FRAUD,
                B.DIGITAL_LENDER,
                "RBI/DoS/2026-27/463",
            ),
            (
                "13641",
                "Commercial Banks - Fraud Risk Management Directions, 2026",
                Topic.FRAUD,
                B.BANK,
                "RBI/DoS/2026-27/412",
            ),
        ]
    ],  # fmt: skip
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
            if c.ref_no and doc.ref_no != c.ref_no:
                doc.ref_no = c.ref_no
                changed.append(f"ref {c.ref_no}")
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


def due_reparses(
    factory: sessionmaker[Session], corrections: list[Correction] | None = None
) -> list[int]:
    """Documents a correction asks to re-parse that nobody has reviewed anything in yet."""
    out = []
    with factory() as s:
        for c in corrections if corrections is not None else CORRECTIONS:
            if c.reparse_if_parsed_before is None:
                continue
            doc = _find(s, c.url)
            if doc is None or doc.parsed_at is None or doc.parsed_at >= c.reparse_if_parsed_before:
                continue
            paras = select(Paragraph.id).where(Paragraph.document_id == doc.id)
            reviewed = s.scalar(
                select(func.count())
                .select_from(Obligation)
                .where(
                    Obligation.paragraph_id.in_(paras),
                    Obligation.status != ReviewStatus.PENDING_REVIEW.value,
                )
            ) or s.scalar(
                select(func.count())
                .select_from(Amendment)
                .where(
                    Amendment.status == ReviewStatus.APPROVED.value,
                    or_(
                        Amendment.source_paragraph_id.in_(paras),
                        Amendment.resulting_paragraph_id.in_(paras),
                    ),
                )
            )
            if reviewed:
                log.warning("not re-parsing document %s: some of its work is reviewed", doc.id)
                continue
            out.append(doc.id)
    return out
