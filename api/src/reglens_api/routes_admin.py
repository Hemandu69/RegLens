"""GET /admin/health: is RegLens keeping up? For the people listed in ADMIN_EMAILS only.

Counts and timings only. It reads across organisations, so it never returns question text,
answers, notes or who asked: just how many, how fast and how often RegLens declined.
"""

from datetime import UTC, date, datetime, timedelta
from typing import Annotated, Any

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from reglens_api.auth import Viewer, require_viewer
from reglens_core.config import settings
from reglens_core.db.in_force import document_in_force
from reglens_core.db.models import (
    Amendment,
    Answer,
    Chunk,
    ContactMessage,
    Document,
    EvalRun,
    Job,
    LLMUsage,
    Obligation,
    Paragraph,
    User,
)
from reglens_core.db.vocab import JobStatus, ReviewStatus

router = APIRouter()
STALE_IMPORT_HOURS = 36  # the import runs daily; a day and a half without one is a problem
HEADLINE_METRICS = (
    ("hybrid", "recall@5", "Right paragraph in the top 5 (hybrid search)"),
    ("hybrid", "mrr@5", "Rank of the right paragraph (MRR@5)"),
    ("answer", "answered_rate", "Answerable questions answered"),
    ("answer", "citation_hit_rate", "Answers citing the right paragraph"),
    ("answer", "abstention_recall", "Uncovered questions declined"),
    ("answer", "abstention_precision", "Declines that were right to decline"),
)


def admin_emails() -> set[str]:
    return {e.strip().lower() for e in settings.admin_emails.split(",") if e.strip()}


def is_admin(s: Session, viewer: Viewer) -> bool:
    email = s.scalar(select(User.email).where(User.id == viewer.user_id))
    return bool(email) and email.lower() in admin_emails()


def _job(j: Job | None) -> dict[str, Any] | None:
    if j is None:
        return None
    return {
        "type": j.job_type,
        "status": j.status,
        "finished_at": j.finished_at or j.created_at,
        "result": j.result,
        "error": j.error,
    }


def headline_evals(s: Session) -> dict[str, list[dict[str, Any]]]:
    """Newest value of each headline metric per split (dev, heldout), with when and which code."""
    # Each eval script stores its own kind of run ("hybrid" retrieval, "answer", ...):
    # take the newest of each kind per split and pick out the headline numbers.
    evals: dict[str, list[dict[str, Any]]] = {}
    for run in s.scalars(select(EvalRun).order_by(EvalRun.created_at.desc()).limit(50)):
        rows = evals.setdefault(run.split, [])
        seen = {r["key"] for r in rows}
        for kind, metric, label in HEADLINE_METRICS:
            key = f"{kind}.{metric}"
            value = (run.metrics.get(kind) or {}).get(metric)
            if key not in seen and isinstance(value, int | float):
                rows.append(
                    {
                        "key": key,
                        "label": label,
                        "value": value,
                        "at": run.created_at,
                        "git_sha": run.git_sha[:12],
                    }
                )
    for rows in evals.values():
        order = [f"{k}.{m}" for k, m, _ in HEADLINE_METRICS]
        rows.sort(key=lambda r: order.index(r["key"]))
    return evals


def build(get_session) -> APIRouter:  # type: ignore[no-untyped-def]
    SessionDep = Annotated[Session, Depends(get_session)]  # noqa: N806

    @router.get("/admin/health")
    def health(viewer: Annotated[Viewer, Depends(require_viewer)], s: SessionDep) -> dict[str, Any]:
        if not is_admin(s, viewer):
            raise HTTPException(403, "admins only (ADMIN_EMAILS)")
        now = datetime.now(UTC)

        def last(job_type: str, status: JobStatus | None = JobStatus.SUCCEEDED) -> Job | None:
            q = select(Job).where(Job.job_type == job_type)
            if status:
                q = q.where(Job.status == status.value)
            return s.scalars(q.order_by(Job.created_at.desc()).limit(1)).first()

        last_import = last("ingest_feeds")
        import_age_h = (
            (now - (last_import.finished_at or last_import.created_at)).total_seconds() / 3600
            if last_import
            else None
        )
        failures = s.scalars(
            select(Job)
            .where(Job.status == JobStatus.FAILED.value, Job.created_at >= now - timedelta(days=14))
            .order_by(Job.created_at.desc())
            .limit(10)
        ).all()

        current = Paragraph.effective_to.is_(None)
        has_chunk = select(Chunk.id).where(Chunk.paragraph_id == Paragraph.id).exists()
        unindexed = s.scalar(select(func.count()).where(current, ~has_chunk)) or 0
        index_versions = s.execute(
            select(Chunk.embedding_model_version, func.count()).group_by(
                Chunk.embedding_model_version
            )
        ).all()

        week_ago = now - timedelta(days=7)
        per_day = s.execute(
            select(
                func.date_trunc("day", Answer.created_at).label("day"),
                func.count(),
                func.count().filter(Answer.abstained),
            )
            .where(Answer.created_at >= now - timedelta(days=14))
            .group_by("day")
            .order_by("day")
        ).all()
        lat = s.execute(
            select(
                func.percentile_cont(0.5).within_group(Answer.latency_ms),
                func.percentile_cont(0.95).within_group(Answer.latency_ms),
                func.count(),
                func.count().filter(Answer.abstained),
                func.coalesce(func.sum(Answer.cost_usd), 0),
            ).where(Answer.created_at >= week_ago)
        ).one()

        usage = s.execute(
            select(LLMUsage.provider, LLMUsage.model, LLMUsage.requests, LLMUsage.rate_limited)
            .where(LLMUsage.day == date.today())
            .order_by(LLMUsage.requests.desc())
        ).all()

        evals = headline_evals(s)

        return {
            "now": now,
            "imports": {
                "last_success": _job(last_import),
                "hours_since": round(import_age_h, 1) if import_age_h is not None else None,
                "stale": import_age_h is None or import_age_h > STALE_IMPORT_HOURS,
                "last_daily_run": _job(last("worker_daily", None)),
                "documents": s.scalar(select(func.count(Document.id))),
                "waiting_for_pdf": s.scalar(
                    select(func.count(Document.id)).where(
                        func.cardinality(Document.topics) > 0,
                        Document.file_url.is_not(None),
                        Document.file_path.is_(None),
                        document_in_force(),
                        ~select(Paragraph.id).where(Paragraph.document_id == Document.id).exists(),
                    )
                ),
            },
            "failures": [_job(j) for j in failures],
            "review": {
                # Same counts as the review queue: repealed directions don't wait for review.
                "amendments": s.scalar(
                    select(func.count(Amendment.id))
                    .outerjoin(Document, Document.id == Amendment.target_document_id)
                    .where(
                        Amendment.status == ReviewStatus.PENDING_REVIEW.value, document_in_force()
                    )
                ),
                "obligations": s.scalar(
                    select(func.count(Obligation.id))
                    .join(Paragraph, Paragraph.id == Obligation.paragraph_id)
                    .join(Document, Document.id == Paragraph.document_id)
                    .where(
                        Obligation.status == ReviewStatus.PENDING_REVIEW.value, document_in_force()
                    )
                ),
                "obligations_approved": s.scalar(
                    select(func.count(Obligation.id)).where(
                        Obligation.status == ReviewStatus.APPROVED.value
                    )
                ),
            },
            "index": {
                "current_paragraphs": s.scalar(select(func.count()).where(current)),
                "unindexed_paragraphs": unindexed,
                "last_embedded_at": s.scalar(select(func.max(Chunk.created_at))),
                "versions": [{"version": v, "chunks": n} for v, n in index_versions],
            },
            "questions": {
                "per_day": [
                    {"day": d.date().isoformat(), "answers": n, "declined": a}
                    for d, n, a in per_day
                ],
                "week": {
                    "answers": lat[2],
                    "declined": lat[3],
                    "p50_ms": round(lat[0]) if lat[0] is not None else None,
                    "p95_ms": round(lat[1]) if lat[1] is not None else None,
                    "cost_usd": float(lat[4]),
                },
            },
            "llm_today": [
                {"provider": p, "model": m, "requests": r, "rate_limited": rl}
                for p, m, r, rl in usage
            ],
            "digest": _job(last("weekly_digest", None)),
            # The contact form stores every message before emailing it: a gap between
            # received and emailed means the mail settings (CONTACT_TO, Resend) need a look.
            "contact": {
                "received_7d": s.scalar(
                    select(func.count(ContactMessage.id)).where(
                        ContactMessage.created_at >= week_ago
                    )
                ),
                "not_emailed_7d": s.scalar(
                    select(func.count(ContactMessage.id)).where(
                        ContactMessage.created_at >= week_ago, ContactMessage.emailed.is_(False)
                    )
                ),
                "contact_to_set": bool(settings.contact_to.strip()),
                "email_backend": settings.email_backend,
            },
            "evals": evals,
        }

    return router
