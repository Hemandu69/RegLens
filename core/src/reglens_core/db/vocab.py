"""Controlled vocabularies, stored as text + CHECK constraints (easier to extend than enums)."""

from enum import StrEnum


class BusinessType(StrEnum):
    PAYMENT_AGGREGATOR = "payment_aggregator"
    DIGITAL_LENDER = "digital_lender"  # NBFCs and other regulated lenders doing digital lending
    PPI_ISSUER = "ppi_issuer"
    BANK = "bank"


class Topic(StrEnum):
    KYC = "kyc"
    DIGITAL_LENDING = "digital_lending"
    PAYMENT_AGGREGATORS = "payment_aggregators"
    PPI = "ppi"
    CONDUCT = "conduct"  # responsible business conduct, fair practices, Key Fact Statements
    OUTSOURCING = "outsourcing"
    FRAUD = "fraud"  # fraud risk management


class DocumentType(StrEnum):
    CIRCULAR = "circular"
    NOTIFICATION = "notification"
    MASTER_DIRECTION = "master_direction"
    MASTER_CIRCULAR = "master_circular"
    PRESS_RELEASE = "press_release"
    OTHER = "other"


class AmendmentAction(StrEnum):
    AMEND = "amend"
    SUBSTITUTE = "substitute"
    INSERT = "insert"
    DELETE = "delete"


class AmendmentOrigin(StrEnum):
    FOOTNOTE = "footnote"  # "Amended vide circular X dated D" in a consolidated direction
    CIRCULAR = "circular"  # read from the amending circular's own text
    MANUAL = "manual"


class ReviewStatus(StrEnum):
    PENDING_REVIEW = "pending_review"
    APPROVED = "approved"
    REJECTED = "rejected"


class ExtractedBy(StrEnum):
    RULE = "rule"
    LLM = "llm"
    MANUAL = "manual"


class OrgRole(StrEnum):
    ADMIN = "admin"
    MEMBER = "member"


class TrackerStatus(StrEnum):
    TODO = "todo"
    IN_PROGRESS = "in_progress"
    DONE = "done"
    NOT_APPLICABLE = "not_applicable"


class JobStatus(StrEnum):
    QUEUED = "queued"
    RUNNING = "running"
    SUCCEEDED = "succeeded"
    FAILED = "failed"


def values(enum: type[StrEnum]) -> list[str]:
    return [e.value for e in enum]
