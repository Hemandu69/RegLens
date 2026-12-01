"""Following directions and paragraphs, and the emails when they change.

Only approved changes trigger an alert: a change waits in the review queue until a person
checks it, and nothing unreviewed reaches users. Each approved amendment is alerted once
(`Amendment.alerted_at`), whoever approves it and however (the review page, the CLI); the
API sends right after an approval and the daily job catches anything missed.
"""

import logging
from collections import defaultdict
from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, date, datetime

from sqlalchemy import select
from sqlalchemy.orm import Session, sessionmaker

from reglens_core.db.models import Amendment, Document, Paragraph, User, Watch
from reglens_core.db.vocab import ReviewStatus
from reglens_core.mailer import Message

log = logging.getLogger(__name__)


def covers(watched: str, para_no: str) -> bool:
    """Following "" covers the whole document; "42" covers 42, 42(1), 42(1)(a), 42.1."""
    if not watched:
        return True
    return para_no == watched or para_no.startswith((f"{watched}(", f"{watched}."))


@dataclass
class Change:
    amendment_id: int
    document_id: int
    document_title: str
    ref_no: str | None
    para_no: str
    action: str
    effective_from: date | None
    old_text: str | None
    new_text: str | None
    paragraph_id: int | None  # the version to link to


def _change(s: Session, a: Amendment) -> Change | None:
    doc = s.get(Document, a.target_document_id) if a.target_document_id else None
    if doc is None or not a.target_para_no:
        return None
    new = s.get(Paragraph, a.resulting_paragraph_id) if a.resulting_paragraph_id else None
    old = s.get(Paragraph, a.target_paragraph_id) if a.target_paragraph_id else None
    return Change(
        amendment_id=a.id,
        document_id=doc.id,
        document_title=doc.title,
        ref_no=doc.ref_no,
        para_no=a.target_para_no,
        action=a.action,
        effective_from=a.effective_from,
        old_text=(old.text if old and old.id != (new.id if new else None) else None) or a.old_text,
        new_text=(new.text if new else None) or a.new_text,
        paragraph_id=new.id if new else (old.id if old else None),
    )


def send_change_alerts(
    factory: sessionmaker[Session],
    send: Callable[[Message], bool],
    site: str,
    limit: int = 500,
) -> dict[str, int]:
    """Email each follower once about approved changes not yet alerted, then mark them."""
    from reglens_core import emails

    now = datetime.now(UTC)
    per_person: dict[str, list[Change]] = defaultdict(list)
    with factory.begin() as s:
        pending = s.scalars(
            select(Amendment)
            .where(
                Amendment.status == ReviewStatus.APPROVED.value,
                Amendment.alerted_at.is_(None),
            )
            .order_by(Amendment.reviewed_at.nulls_last(), Amendment.id)
            .limit(limit)
            .with_for_update(skip_locked=True)  # the API and the daily job never double-send
        ).all()
        for a in pending:
            a.alerted_at = now
            change = _change(s, a)
            if change is None:
                continue
            rows = s.execute(
                select(User.email, Watch.para_no)
                .join(Watch, Watch.user_id == User.id)
                .where(Watch.document_id == change.document_id)
            ).all()
            for email in {e for e, watched in rows if covers(watched, change.para_no)}:
                per_person[email].append(change)
    sent = failed = 0
    for email, changes in per_person.items():
        if send(emails.change_alert(email, changes, site)):
            sent += 1
        else:
            failed += 1
    result = {"changes": len(pending), "emails": sent, "failed": failed}
    if pending:
        log.info("change alerts: %s", result)
    return result
