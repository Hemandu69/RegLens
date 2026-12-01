"""SQLAlchemy models for RegLens.

Shared (public) regulation data: documents, paragraphs, amendments, chunks, obligations.
Organisation data (row-level security): org_obligations, questions, answers, feedback.
The migration in core/migrations is the source of truth for RLS policies and grants.
"""

from datetime import date, datetime
from decimal import Decimal
from enum import StrEnum
from typing import Any
from uuid import UUID, uuid4

from pgvector.sqlalchemy import Vector
from sqlalchemy import (
    BigInteger,
    Boolean,
    CheckConstraint,
    Computed,
    Date,
    DateTime,
    Float,
    ForeignKey,
    ForeignKeyConstraint,
    Identity,
    Index,
    Integer,
    MetaData,
    Numeric,
    Text,
    UniqueConstraint,
    func,
)
from sqlalchemy import (
    text as sa_text,
)
from sqlalchemy.dialects.postgresql import ARRAY, JSONB, TSVECTOR
from sqlalchemy.dialects.postgresql import UUID as PG_UUID
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column

from reglens_core.db.vocab import (
    AmendmentAction,
    AmendmentOrigin,
    BusinessType,
    DocumentType,
    ExtractedBy,
    JobStatus,
    OrgRole,
    ReviewStatus,
    Topic,
    TrackerStatus,
    values,
)

# bge-small-en-v1.5 produces 384-dim vectors. Changing model => new migration + re-embed.
EMBEDDING_DIM = 384

NAMING = {
    "ix": "ix_%(table_name)s_%(column_0_N_name)s",
    "uq": "uq_%(table_name)s_%(column_0_N_name)s",
    "ck": "ck_%(table_name)s_%(constraint_name)s",
    "fk": "fk_%(table_name)s_%(column_0_name)s_%(referred_table_name)s",
    "pk": "pk_%(table_name)s",
}


class Base(DeclarativeBase):
    metadata = MetaData(naming_convention=NAMING)


def _quoted(enum: type[StrEnum]) -> str:
    return ", ".join(f"'{v}'" for v in values(enum))


def check_in(column: str, enum: type[StrEnum]) -> CheckConstraint:
    return CheckConstraint(f"{column} IN ({_quoted(enum)})", name=f"{column}_valid")


def check_subset(column: str, enum: type[StrEnum]) -> CheckConstraint:
    return CheckConstraint(f"{column} <@ ARRAY[{_quoted(enum)}]::text[]", name=f"{column}_valid")


def _pk() -> Mapped[int]:
    return mapped_column(BigInteger, Identity(always=True), primary_key=True)


def _uuid_pk() -> Mapped[UUID]:
    return mapped_column(
        PG_UUID(as_uuid=True), primary_key=True, server_default=sa_text("gen_random_uuid()")
    )


def _created_at() -> Mapped[datetime]:
    return mapped_column(DateTime(timezone=True), server_default=func.now(), nullable=False)


def _text_array() -> Mapped[list[str]]:
    return mapped_column(ARRAY(Text), server_default=sa_text("'{}'::text[]"), nullable=False)


# --------------------------------------------------------------------------- accounts


class Organisation(Base):
    __tablename__ = "organisations"

    id: Mapped[UUID] = _uuid_pk()
    name: Mapped[str] = mapped_column(Text, nullable=False)
    slug: Mapped[str] = mapped_column(Text, nullable=False, unique=True)
    business_types: Mapped[list[str]] = _text_array()
    # Members join with this code; admins can rotate it. NULL for the public demo org.
    invite_code: Mapped[str | None] = mapped_column(Text, unique=True)
    created_at: Mapped[datetime] = _created_at()

    __table_args__ = (check_subset("business_types", BusinessType),)


class User(Base):
    """Minimal user row. Auth.js adapter tables (accounts, sessions) arrive with the UI step."""

    __tablename__ = "users"

    id: Mapped[UUID] = _uuid_pk()
    email: Mapped[str] = mapped_column(Text, nullable=False)
    name: Mapped[str | None] = mapped_column(Text)
    # Weekly digest emails are on by default for organisation members; one click turns them off.
    digest_opt_out: Mapped[bool] = mapped_column(
        Boolean, nullable=False, server_default=sa_text("false")
    )
    # "New sign-in" emails: on by default, at most one a day (last_signin_email_at).
    signin_emails: Mapped[bool] = mapped_column(
        Boolean, nullable=False, server_default=sa_text("true")
    )
    last_signin_email_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_at: Mapped[datetime] = _created_at()

    __table_args__ = (Index("uq_users_lower_email", func.lower(email), unique=True),)


class OrgInvite(Base):
    """Invitations an admin sent by email. Also the per-organisation daily cap on sending."""

    __tablename__ = "org_invites"

    id: Mapped[int] = _pk()
    org_id: Mapped[UUID] = mapped_column(
        ForeignKey("organisations.id", ondelete="CASCADE"), nullable=False
    )
    email: Mapped[str] = mapped_column(Text, nullable=False)
    invited_by_id: Mapped[UUID | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
    created_at: Mapped[datetime] = _created_at()

    __table_args__ = (Index(None, "org_id", "created_at"),)


class ContactMessage(Base):
    """Questions and feedback from the site's contact form. Kept even if the email fails."""

    __tablename__ = "contact_messages"

    id: Mapped[int] = _pk()
    name: Mapped[str | None] = mapped_column(Text)
    email: Mapped[str] = mapped_column(Text, nullable=False)
    message: Mapped[str] = mapped_column(Text, nullable=False)
    emailed: Mapped[bool] = mapped_column(Boolean, nullable=False, server_default=sa_text("false"))
    created_at: Mapped[datetime] = _created_at()

    __table_args__ = (Index(None, "email", "created_at"),)


class DigestSubscriber(Base):
    """The weekly digest for people without an account: email only, double opt-in.

    `token` is the secret in the confirm and unsubscribe links. Nothing is sent until
    `confirmed_at` is set; unsubscribing deletes the row.
    """

    __tablename__ = "digest_subscribers"

    id: Mapped[int] = _pk()
    email: Mapped[str] = mapped_column(Text, nullable=False)  # stored lower-case
    business_types: Mapped[list[str]] = _text_array()  # [] = every business type
    token: Mapped[str] = mapped_column(Text, nullable=False, unique=True)
    confirmed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    confirm_sent_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_at: Mapped[datetime] = _created_at()

    __table_args__ = (
        UniqueConstraint("email"),
        check_subset("business_types", BusinessType),
    )


class Watch(Base):
    """A person follows a direction ("" para_no) or one paragraph of it, and is emailed when
    a reviewed change to it is approved. Following "42" covers 42(1), 42(1)(a) and so on.
    Personal, not organisation data: every query filters by the user."""

    __tablename__ = "watches"

    id: Mapped[int] = _pk()
    user_id: Mapped[UUID] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), nullable=False
    )
    document_id: Mapped[int] = mapped_column(
        ForeignKey("documents.id", ondelete="CASCADE"), nullable=False
    )
    para_no: Mapped[str] = mapped_column(Text, nullable=False, server_default=sa_text("''"))
    created_at: Mapped[datetime] = _created_at()

    __table_args__ = (
        UniqueConstraint("user_id", "document_id", "para_no"),
        Index(None, "document_id"),
    )


class SharedAnswer(Base):
    """A public snapshot of one answer, made when the person who asked pressed Share.

    Built on the server from the stored answer and its paragraphs (never from what a
    browser sends), so a share link can't carry invented citations. Public by design:
    no organisation, user or notes in it, and no RLS.
    """

    __tablename__ = "shared_answers"

    token: Mapped[str] = mapped_column(Text, primary_key=True)  # in the URL: /a/<token>
    answer_id: Mapped[int] = mapped_column(BigInteger, nullable=False, unique=True)
    snapshot: Mapped[Any] = mapped_column(JSONB, nullable=False)
    views: Mapped[int] = mapped_column(Integer, nullable=False, server_default=sa_text("0"))
    created_at: Mapped[datetime] = _created_at()


class OrgMembership(Base):
    __tablename__ = "org_memberships"

    org_id: Mapped[UUID] = mapped_column(
        ForeignKey("organisations.id", ondelete="CASCADE"), primary_key=True
    )
    user_id: Mapped[UUID] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), primary_key=True
    )
    role: Mapped[str] = mapped_column(Text, nullable=False, server_default=OrgRole.MEMBER.value)
    created_at: Mapped[datetime] = _created_at()

    __table_args__ = (check_in("role", OrgRole), Index(None, "user_id"))


# --------------------------------------------------------------------------- regulations


class Document(Base):
    __tablename__ = "documents"

    id: Mapped[int] = _pk()
    ref_no: Mapped[str | None] = mapped_column(Text)  # e.g. "RBI/2025-26/12"
    title: Mapped[str] = mapped_column(Text, nullable=False)
    doc_type: Mapped[str] = mapped_column(Text, nullable=False)
    department: Mapped[str | None] = mapped_column(Text)
    issued_on: Mapped[date | None] = mapped_column(Date)
    url: Mapped[str] = mapped_column(Text, nullable=False, unique=True)  # official RBI page
    file_url: Mapped[str | None] = mapped_column(Text)  # official PDF link
    file_hash: Mapped[str | None] = mapped_column(Text, unique=True)  # sha256 of raw file
    file_path: Mapped[str | None] = mapped_column(Text)  # under data/raw/ (gitignored)
    mime_type: Mapped[str | None] = mapped_column(Text)
    topics: Mapped[list[str]] = _text_array()
    applies_to: Mapped[list[str]] = _text_array()
    applies_to_confirmed: Mapped[bool] = mapped_column(
        Boolean, nullable=False, server_default=sa_text("false")
    )
    withdrawn_on: Mapped[date | None] = mapped_column(Date)
    parser_version: Mapped[str | None] = mapped_column(Text)  # re-parse when this changes
    parsed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_at: Mapped[datetime] = _created_at()
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now(), nullable=False
    )

    __table_args__ = (
        check_in("doc_type", DocumentType),
        check_subset("topics", Topic),
        check_subset("applies_to", BusinessType),
        Index(None, "issued_on"),
        Index(None, "topics", postgresql_using="gin"),
        Index(None, "applies_to", postgresql_using="gin"),
        Index(
            "ix_documents_ref_no_trgm",
            "ref_no",
            postgresql_using="gin",
            postgresql_ops={"ref_no": "gin_trgm_ops"},
        ),
    )


class Paragraph(Base):
    """One version of one numbered paragraph.

    The logical paragraph is (document_id, para_no). Each amendment that changes it closes
    the current row (effective_to) and inserts a new row. Citations point at a specific
    version (paragraphs.id), so an answer always shows exactly which text it relied on.
    """

    __tablename__ = "paragraphs"

    id: Mapped[int] = _pk()
    document_id: Mapped[int] = mapped_column(
        ForeignKey("documents.id", ondelete="CASCADE"), nullable=False
    )
    para_no: Mapped[str] = mapped_column(Text, nullable=False)  # official "5.2.1", or "preamble"
    heading_path: Mapped[str | None] = mapped_column(Text)  # "Chapter VI > 38 > 38.1"
    text: Mapped[str] = mapped_column(Text, nullable=False)
    is_table: Mapped[bool] = mapped_column(Boolean, nullable=False, server_default=sa_text("false"))
    table_data: Mapped[Any | None] = mapped_column(JSONB)  # rows/cells when is_table
    position: Mapped[int] = mapped_column(Integer, nullable=False)  # reading order in document
    page: Mapped[int | None] = mapped_column(Integer)
    # [{marker, text, links, date}] e.g. "Amended vide circular ... dated October 17, 2023"
    footnotes: Mapped[Any] = mapped_column(
        JSONB, nullable=False, server_default=sa_text("'[]'::jsonb")
    )
    effective_from: Mapped[date] = mapped_column(Date, nullable=False)
    effective_to: Mapped[date | None] = mapped_column(Date)  # exclusive; NULL = current
    superseded_by_id: Mapped[int | None] = mapped_column(
        ForeignKey("paragraphs.id", ondelete="SET NULL")
    )
    created_at: Mapped[datetime] = _created_at()

    __table_args__ = (
        CheckConstraint(
            "effective_to IS NULL OR effective_to > effective_from", name="effective_range"
        ),
        UniqueConstraint("document_id", "para_no", "effective_from"),
        # Never two "current" versions of the same paragraph.
        Index(
            "uq_paragraphs_one_current_version",
            "document_id",
            "para_no",
            unique=True,
            postgresql_where=sa_text("effective_to IS NULL"),
        ),
        Index(None, "document_id", "position"),
        Index(None, "effective_from", "effective_to"),
    )


class Amendment(Base):
    """A detected change: a source (circular, or a footnote naming one) amends, substitutes,
    inserts or deletes a target paragraph.

    Nothing here is trusted until status = approved (review queue). Approving builds paragraph
    versions where the text is known (amendments/apply.py).
    """

    __tablename__ = "amendments"

    id: Mapped[int] = _pk()
    origin: Mapped[str] = mapped_column(
        Text, nullable=False, server_default=AmendmentOrigin.CIRCULAR.value
    )
    # NULL when the amending circular isn't imported (e.g. "amendment dated April 20, 2018"
    # with no link): source_ref_text / source_url still say what it was.
    source_document_id: Mapped[int | None] = mapped_column(
        ForeignKey("documents.id", ondelete="CASCADE")
    )
    source_ref_text: Mapped[str | None] = mapped_column(Text)
    source_url: Mapped[str | None] = mapped_column(Text)
    source_paragraph_id: Mapped[int | None] = mapped_column(
        ForeignKey("paragraphs.id", ondelete="SET NULL")
    )
    target_document_id: Mapped[int | None] = mapped_column(  # NULL until resolved
        ForeignKey("documents.id", ondelete="CASCADE")
    )
    target_ref_text: Mapped[str | None] = mapped_column(Text)  # target as written in source
    target_para_no: Mapped[str | None] = mapped_column(Text)
    target_paragraph_id: Mapped[int | None] = mapped_column(  # exact version, when known
        ForeignKey("paragraphs.id", ondelete="SET NULL")
    )
    action: Mapped[str] = mapped_column(Text, nullable=False)
    new_text: Mapped[str | None] = mapped_column(Text)
    old_text: Mapped[str | None] = mapped_column(Text)  # e.g. "Deleted portion read as: ..."
    evidence_text: Mapped[str | None] = mapped_column(Text)  # sentence the link came from
    effective_from: Mapped[date | None] = mapped_column(Date)
    status: Mapped[str] = mapped_column(
        Text, nullable=False, server_default=ReviewStatus.PENDING_REVIEW.value
    )
    extracted_by: Mapped[str] = mapped_column(Text, nullable=False)
    confidence: Mapped[float | None] = mapped_column(Float)
    resulting_paragraph_id: Mapped[int | None] = mapped_column(
        ForeignKey("paragraphs.id", ondelete="SET NULL")
    )
    reviewed_by_id: Mapped[UUID | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
    reviewed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    review_note: Mapped[str | None] = mapped_column(Text)
    # When followers of the changed paragraph were emailed (approved changes only, once).
    alerted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    # Same detection twice (re-runs) => same fingerprint => no duplicate in the queue.
    fingerprint: Mapped[str] = mapped_column(Text, nullable=False, unique=True)
    created_at: Mapped[datetime] = _created_at()

    __table_args__ = (
        check_in("action", AmendmentAction),
        check_in("origin", AmendmentOrigin),
        CheckConstraint(
            "source_document_id IS NOT NULL OR source_ref_text IS NOT NULL OR source_url "
            "IS NOT NULL",
            name="has_source",
        ),
        check_in("status", ReviewStatus),
        check_in("extracted_by", ExtractedBy),
        Index(None, "status"),
        Index(None, "target_document_id", "target_para_no"),
        Index(None, "source_document_id"),
    )


class Chunk(Base):
    """Retrieval unit. Usually one per paragraph; long paragraphs are split (chunk_index > 0)."""

    __tablename__ = "chunks"

    id: Mapped[int] = _pk()
    paragraph_id: Mapped[int] = mapped_column(
        ForeignKey("paragraphs.id", ondelete="CASCADE"), nullable=False
    )
    chunk_index: Mapped[int] = mapped_column(Integer, nullable=False, server_default=sa_text("0"))
    heading_path: Mapped[str | None] = mapped_column(Text)
    text: Mapped[str] = mapped_column(Text, nullable=False)
    # Opening of the parent paragraph for short clauses ("(iii) the balance ... 50,000" is
    # meaningless without "banks shall open a Small Account ..."). Embedded, not full-text.
    context: Mapped[str | None] = mapped_column(Text)
    embedding: Mapped[list[float] | None] = mapped_column(Vector(EMBEDDING_DIM))
    embedding_model_version: Mapped[str | None] = mapped_column(Text)
    tsv: Mapped[Any] = mapped_column(
        TSVECTOR,
        Computed(
            "setweight(to_tsvector('english', coalesce(heading_path, '')), 'B') || "
            "setweight(to_tsvector('english', text), 'A')",
            persisted=True,
        ),
    )
    created_at: Mapped[datetime] = _created_at()

    __table_args__ = (
        UniqueConstraint("paragraph_id", "chunk_index"),
        CheckConstraint(
            "(embedding IS NULL) = (embedding_model_version IS NULL)", name="embedding_versioned"
        ),
        Index(None, "tsv", postgresql_using="gin"),
        Index(
            "ix_chunks_embedding_hnsw",
            "embedding",
            postgresql_using="hnsw",
            postgresql_ops={"embedding": "vector_cosine_ops"},
        ),
    )


class Obligation(Base):
    __tablename__ = "obligations"

    id: Mapped[int] = _pk()
    paragraph_id: Mapped[int] = mapped_column(
        ForeignKey("paragraphs.id", ondelete="CASCADE"), nullable=False
    )
    actor: Mapped[str] = mapped_column(Text, nullable=False)  # who must act
    action: Mapped[str] = mapped_column(Text, nullable=False)  # what they must do
    deadline_text: Mapped[str | None] = mapped_column(Text)  # "not later than 30 days"
    deadline_date: Mapped[date | None] = mapped_column(Date)
    applies_to: Mapped[list[str]] = _text_array()  # empty = every regulated entity
    evidence: Mapped[str | None] = mapped_column(Text)  # the paragraph's own words
    # Extraction sets a stable one per paragraph version; manual entries get a random one.
    fingerprint: Mapped[str] = mapped_column(
        Text, nullable=False, unique=True, default=lambda: uuid4().hex
    )
    status: Mapped[str] = mapped_column(
        Text, nullable=False, server_default=ReviewStatus.PENDING_REVIEW.value
    )
    extracted_by: Mapped[str] = mapped_column(Text, nullable=False)
    review_note: Mapped[str | None] = mapped_column(Text)
    reviewed_by_id: Mapped[UUID | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
    reviewed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_at: Mapped[datetime] = _created_at()

    __table_args__ = (
        check_in("status", ReviewStatus),
        check_in("extracted_by", ExtractedBy),
        check_subset("applies_to", BusinessType),
        Index(None, "paragraph_id"),
        Index(None, "status"),
    )


# --------------------------------------------------------------------------- org data (RLS)


class OrgObligation(Base):
    __tablename__ = "org_obligations"

    id: Mapped[int] = _pk()
    org_id: Mapped[UUID] = mapped_column(
        ForeignKey("organisations.id", ondelete="CASCADE"), nullable=False
    )
    obligation_id: Mapped[int] = mapped_column(
        ForeignKey("obligations.id", ondelete="CASCADE"), nullable=False
    )
    owner_user_id: Mapped[UUID | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
    status: Mapped[str] = mapped_column(
        Text, nullable=False, server_default=TrackerStatus.TODO.value
    )
    notes: Mapped[str | None] = mapped_column(Text)  # never sent to an LLM
    # The team's own date for it (RBI rarely gives one); repeats if the duty recurs.
    due_date: Mapped[date | None] = mapped_column(Date)
    updated_by_id: Mapped[UUID | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
    created_at: Mapped[datetime] = _created_at()
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now(), nullable=False
    )

    __table_args__ = (
        check_in("status", TrackerStatus),
        UniqueConstraint("org_id", "obligation_id"),
    )


class Question(Base):
    __tablename__ = "questions"

    id: Mapped[int] = _pk()
    org_id: Mapped[UUID] = mapped_column(
        ForeignKey("organisations.id", ondelete="CASCADE"), nullable=False
    )
    user_id: Mapped[UUID | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
    query: Mapped[str] = mapped_column(Text, nullable=False)
    business_type: Mapped[str | None] = mapped_column(Text)
    as_of: Mapped[date] = mapped_column(Date, nullable=False, server_default=func.current_date())
    filters: Mapped[Any] = mapped_column(JSONB, nullable=False, server_default=sa_text("'{}'"))
    created_at: Mapped[datetime] = _created_at()

    __table_args__ = (
        CheckConstraint(
            f"business_type IS NULL OR business_type IN ({_quoted(BusinessType)})",
            name="business_type_valid",
        ),
        Index(None, "org_id", "created_at"),
        UniqueConstraint("id", "org_id"),  # target for same-org composite FKs
    )


# FK checks bypass RLS, so a plain FK on question_id would let one org attach rows to another
# org's question. Composite (child_id, org_id) FKs force the parent to be in the same org.


class Answer(Base):
    __tablename__ = "answers"

    id: Mapped[int] = _pk()
    question_id: Mapped[int] = mapped_column(BigInteger, nullable=False)
    org_id: Mapped[UUID] = mapped_column(  # denormalised for RLS
        ForeignKey("organisations.id", ondelete="CASCADE"), nullable=False
    )
    retrieved_chunk_ids: Mapped[list[int]] = mapped_column(
        ARRAY(BigInteger), nullable=False, server_default=sa_text("'{}'::bigint[]")
    )
    cited_paragraph_ids: Mapped[list[int]] = mapped_column(
        ARRAY(BigInteger), nullable=False, server_default=sa_text("'{}'::bigint[]")
    )
    answer: Mapped[Any | None] = mapped_column(JSONB)  # validated {claims: [{text, para_ids}]}
    abstained: Mapped[bool] = mapped_column(
        Boolean, nullable=False, server_default=sa_text("false")
    )
    abstain_reason: Mapped[str | None] = mapped_column(Text)
    top_rerank_score: Mapped[float | None] = mapped_column(Float)
    llm_provider: Mapped[str | None] = mapped_column(Text)
    llm_model: Mapped[str | None] = mapped_column(Text)
    embedding_model_version: Mapped[str | None] = mapped_column(Text)
    prompt_version: Mapped[str | None] = mapped_column(Text)
    latency_ms: Mapped[int | None] = mapped_column(Integer)
    prompt_tokens: Mapped[int | None] = mapped_column(Integer)
    completion_tokens: Mapped[int | None] = mapped_column(Integer)
    cost_usd: Mapped[Decimal | None] = mapped_column(Numeric(10, 6))
    created_at: Mapped[datetime] = _created_at()

    __table_args__ = (
        CheckConstraint("NOT abstained OR abstain_reason IS NOT NULL", name="abstain_has_reason"),
        ForeignKeyConstraint(
            ["question_id", "org_id"], ["questions.id", "questions.org_id"], ondelete="CASCADE"
        ),
        UniqueConstraint("id", "org_id"),
        Index(None, "question_id"),
        Index(None, "org_id", "created_at"),
    )


class Feedback(Base):
    __tablename__ = "feedback"

    id: Mapped[int] = _pk()
    answer_id: Mapped[int] = mapped_column(BigInteger, nullable=False)
    org_id: Mapped[UUID] = mapped_column(
        ForeignKey("organisations.id", ondelete="CASCADE"), nullable=False
    )
    user_id: Mapped[UUID | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
    helpful: Mapped[bool | None] = mapped_column(Boolean)
    wrong_citation: Mapped[bool] = mapped_column(
        Boolean, nullable=False, server_default=sa_text("false")
    )
    comment: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[datetime] = _created_at()

    __table_args__ = (
        ForeignKeyConstraint(
            ["answer_id", "org_id"], ["answers.id", "answers.org_id"], ondelete="CASCADE"
        ),
        Index(None, "answer_id"),
    )


# --------------------------------------------------------------------------- ops


class Job(Base):
    """Scheduled/background work (imports, parsing, embedding, digests). Also the import log."""

    __tablename__ = "jobs"

    id: Mapped[int] = _pk()
    job_type: Mapped[str] = mapped_column(Text, nullable=False)  # "ingest_listing", "embed", ...
    status: Mapped[str] = mapped_column(Text, nullable=False, server_default=JobStatus.QUEUED.value)
    payload: Mapped[Any] = mapped_column(JSONB, nullable=False, server_default=sa_text("'{}'"))
    result: Mapped[Any | None] = mapped_column(JSONB)  # counts: new docs, skipped, failed...
    attempts: Mapped[int] = mapped_column(Integer, nullable=False, server_default=sa_text("0"))
    error: Mapped[str | None] = mapped_column(Text)
    scheduled_for: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )
    started_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_at: Mapped[datetime] = _created_at()

    __table_args__ = (
        check_in("status", JobStatus),
        Index(None, "job_type", "status", "created_at"),
        Index(None, "status", "scheduled_for"),
    )


class EvalRun(Base):
    __tablename__ = "eval_runs"

    id: Mapped[int] = _pk()
    git_sha: Mapped[str] = mapped_column(Text, nullable=False)
    split: Mapped[str] = mapped_column(Text, nullable=False)
    config: Mapped[Any] = mapped_column(JSONB, nullable=False, server_default=sa_text("'{}'"))
    metrics: Mapped[Any] = mapped_column(JSONB, nullable=False)
    created_at: Mapped[datetime] = _created_at()

    __table_args__ = (
        CheckConstraint("split IN ('dev', 'heldout')", name="split_valid"),
        Index(None, "created_at"),
    )


class LLMUsage(Base):
    """Requests and tokens per free LLM provider/model per day, so the fallback chain stops
    *before* a daily free-tier cap instead of after it."""

    __tablename__ = "llm_usage"

    provider: Mapped[str] = mapped_column(Text, primary_key=True)
    model: Mapped[str] = mapped_column(Text, primary_key=True)
    day: Mapped[date] = mapped_column(Date, primary_key=True)  # UTC
    requests: Mapped[int] = mapped_column(Integer, nullable=False, server_default=sa_text("0"))
    rate_limited: Mapped[int] = mapped_column(Integer, nullable=False, server_default=sa_text("0"))
    prompt_tokens: Mapped[int] = mapped_column(
        BigInteger, nullable=False, server_default=sa_text("0")
    )
    completion_tokens: Mapped[int] = mapped_column(
        BigInteger, nullable=False, server_default=sa_text("0")
    )


class AnswerCache(Base):
    """Validated answers keyed by everything the LLM saw (question, date, filters, the exact
    retrieved chunks, prompt version). Same input => same answer, no LLM call. New or
    re-parsed paragraphs change the chunk IDs, so stale entries are never hit.

    Holds no organisation or user data: only a hash of the question and the answer."""

    __tablename__ = "answer_cache"

    key: Mapped[str] = mapped_column(Text, primary_key=True)  # sha256
    result: Mapped[Any] = mapped_column(JSONB, nullable=False)  # status, claims, missing
    provider: Mapped[str | None] = mapped_column(Text)
    model: Mapped[str | None] = mapped_column(Text)
    hits: Mapped[int] = mapped_column(Integer, nullable=False, server_default=sa_text("0"))
    created_at: Mapped[datetime] = _created_at()

    __table_args__ = (Index(None, "created_at"),)
