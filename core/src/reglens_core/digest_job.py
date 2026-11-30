"""Send the weekly digest to everyone who wants it. Run every Monday morning (scheduler).

Recipients: members of any organisation who haven't opted out. A person in several
organisations gets one email covering all their business types (an organisation with no
business type set means "everything"). Nobody gets an email for a week with no news.

Safe to run twice: a week already sent is skipped unless force=True. The result is logged
in the jobs table, which the admin dashboard reads.
"""

import logging
from dataclasses import asdict, dataclass, field
from datetime import UTC, date, datetime

from sqlalchemy import select
from sqlalchemy.orm import Session, sessionmaker

from reglens_core import digest
from reglens_core.config import settings
from reglens_core.db.models import DigestSubscriber, Job, Organisation, OrgMembership, User
from reglens_core.db.vocab import JobStatus
from reglens_core.mailer import Mailer, MailError, Message

log = logging.getLogger(__name__)
JOB_TYPE = "weekly_digest"


@dataclass
class DigestRun:
    week_start: str
    recipients: int = 0
    sent: int = 0
    empty: int = 0
    failed: int = 0
    skipped_already_sent: bool = False
    backend: str = ""
    errors: list[str] = field(default_factory=list)


def recipients(s: Session) -> dict[str, list[str]]:
    """{email: business types to cover}. [] means every type."""
    out: dict[str, set[str] | None] = {}
    rows = s.execute(
        select(User.email, Organisation.business_types)
        .join(OrgMembership, OrgMembership.user_id == User.id)
        .join(Organisation, Organisation.id == OrgMembership.org_id)
        .where(User.digest_opt_out.is_(False))
    ).all()
    for email, types in rows:
        if not types:
            out[email] = None  # everything
        elif out.get(email, set()) is not None:
            out[email] = (out.get(email) or set()) | set(types)
    return {email: sorted(t) if t else [] for email, t in out.items()}


def subscribers(s: Session) -> dict[str, tuple[list[str], str]]:
    """Confirmed email-only subscribers: {email: (business types, unsubscribe token)}."""
    rows = s.execute(
        select(
            DigestSubscriber.email, DigestSubscriber.business_types, DigestSubscriber.token
        ).where(DigestSubscriber.confirmed_at.is_not(None))
    ).all()
    return {email: (sorted(types or []), token) for email, types, token in rows}


def already_sent(s: Session, week_start: date) -> bool:
    return (
        s.scalar(
            select(Job.id).where(
                Job.job_type == JOB_TYPE,
                Job.status == JobStatus.SUCCEEDED.value,
                Job.payload["week_start"].astext == week_start.isoformat(),
                Job.payload["dry_run"].astext == "false",
            )
        )
        is not None
    )


def send_weekly(
    factory: sessionmaker[Session],
    mailer: Mailer,
    week_start: date | None = None,
    force: bool = False,
    site: str | None = None,
) -> DigestRun:
    week = week_start or digest.last_full_week()
    site = (site or settings.site_url).rstrip("/")
    run = DigestRun(week.isoformat(), backend=mailer.name)
    dry_run = mailer.name == "file"
    started = datetime.now(UTC)
    with factory() as s:
        if not force and not dry_run and already_sent(s, week):
            run.skipped_already_sent = True
            return run
        people = recipients(s)
        stop: dict[str, str] = {}
        for email, (types, token) in subscribers(s).items():
            if email not in people:  # members manage the digest on their Organisation page
                people[email] = types
                stop[email] = f"{site}/digest/subscribe?unsubscribe={token}"
        built: dict[tuple[str, ...], digest.Digest] = {}
        for email, types in people.items():
            run.recipients += 1
            key = tuple(types)
            if key not in built:
                built[key] = digest.build(s, week, types)
            d = built[key]
            if d.empty:
                run.empty += 1
                continue
            try:
                mailer.send(
                    Message(
                        email,
                        digest.subject(d),
                        digest.render_text(d, site, stop.get(email)),
                        digest.render_html(d, site, stop.get(email)),
                    )
                )
                run.sent += 1
            except MailError as exc:
                run.failed += 1
                run.errors.append(str(exc))
                log.warning("digest to one recipient failed: %s", exc)

    status = JobStatus.FAILED if run.failed and not run.sent else JobStatus.SUCCEEDED
    with factory.begin() as s:
        s.add(
            Job(
                job_type=JOB_TYPE,
                status=status.value,
                payload={"week_start": week.isoformat(), "dry_run": dry_run},
                result={k: v for k, v in asdict(run).items() if k != "errors"},
                error="; ".join(sorted(set(run.errors)))[:2000] or None,
                started_at=started,
                finished_at=datetime.now(UTC),
                attempts=1,
            )
        )
    return run
