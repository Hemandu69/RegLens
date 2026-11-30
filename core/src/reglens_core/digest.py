"""The weekly change digest: what changed in the RBI rules RegLens tracks, for one business.

A week runs Monday to Sunday (India time). The digest lists:
- new documents imported that week (MVP topics only) and issued recently. Documents whose
  business types haven't been confirmed by a person are listed apart ("not yet checked for
  your business") instead of guessed. Older circulars imported to fill in history are
  counted, not listed;
- rule changes approved that week: paragraphs amended, inserted or deleted, with the date
  each took effect. Changes that took effect long ago (history being filled in) are counted,
  not listed, so a backfill doesn't bury this week's real news;
- obligations approved that week that bind the business.

Only reviewed items appear (hard rule 3). The summary line is built from counts, not
written by an LLM, so it can't say anything the lists don't.
"""

from dataclasses import dataclass, field
from datetime import UTC, date, datetime, time, timedelta
from html import escape
from zoneinfo import ZoneInfo

from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session, aliased

from reglens_core.db.in_force import document_in_force
from reglens_core.db.models import Amendment, Document, Obligation, Paragraph
from reglens_core.db.vocab import BusinessType, ReviewStatus
from reglens_core.obligations import applies_clause

IST = ZoneInfo("Asia/Kolkata")
RECENT_CHANGE_DAYS = 90
RECENT_DOCUMENT_DAYS = 45
DISCLAIMER = (
    "RegLens is a research assistant, not legal advice. Check the official text on "
    "rbi.org.in before acting. Not affiliated with or endorsed by the Reserve Bank of India."
)


@dataclass
class NewDocument:
    id: int
    title: str
    ref_no: str | None
    doc_type: str
    issued_on: date | None
    url: str
    applies_unconfirmed: bool


@dataclass
class Change:
    document_id: int
    document_title: str
    para_no: str | None
    action: str
    effective_from: date | None
    source: str | None
    paragraph_id: int | None


@dataclass
class NewObligation:
    id: int
    document_id: int
    para_no: str
    paragraph_id: int
    actor: str
    action: str
    deadline_text: str | None


@dataclass
class Digest:
    week_start: date
    week_end: date  # inclusive (Sunday)
    business_types: list[str]
    documents: list[NewDocument] = field(default_factory=list)  # confirmed to apply
    unchecked: list[NewDocument] = field(default_factory=list)  # applicability unconfirmed
    older_documents: int = 0
    changes: list[Change] = field(default_factory=list)
    older_changes: int = 0
    obligations: list[NewObligation] = field(default_factory=list)

    @property
    def empty(self) -> bool:
        return not (
            self.documents
            or self.unchecked
            or self.changes
            or self.obligations
            or self.older_changes
            or self.older_documents
        )

    def summary(self) -> str:
        parts = []
        for n, one, many in (
            (len(self.documents) + len(self.unchecked), "new RBI document", "new RBI documents"),
            (len(self.changes), "paragraph changed", "paragraphs changed"),
            (len(self.obligations), "new obligation", "new obligations"),
        ):
            if n:
                parts.append(f"{n} {one if n == 1 else many}")
        if not parts:
            return "No new documents, changes or obligations this week."
        text = ", ".join(parts[:-1]) + (" and " if len(parts) > 1 else "") + parts[-1]
        return text[0].upper() + text[1:] + f" for {audience(self.business_types)}."


def audience(business_types: list[str]) -> str:
    labels = {
        BusinessType.PAYMENT_AGGREGATOR.value: "payment aggregators",
        BusinessType.DIGITAL_LENDER.value: "digital lenders",
        BusinessType.PPI_ISSUER.value: "PPI issuers",
        BusinessType.BANK.value: "banks",
    }
    names = [labels.get(b, b) for b in sorted(business_types)]
    if not names:
        return "all regulated entities"
    return ", ".join(names[:-1]) + (" and " if len(names) > 1 else "") + names[-1]


def last_full_week(today: date | None = None) -> date:
    """Monday of the most recent complete Monday-Sunday week (India time)."""
    today = today or datetime.now(IST).date()
    return today - timedelta(days=today.weekday() + 7)


def _window(week_start: date) -> tuple[datetime, datetime]:
    start = datetime.combine(week_start, time.min, IST).astimezone(UTC)
    return start, start + timedelta(days=7)


def build(s: Session, week_start: date, business_types: list[str]) -> Digest:
    if week_start.weekday() != 0:
        raise ValueError("a digest week starts on a Monday")
    start, end = _window(week_start)
    types = sorted(set(business_types))
    d = Digest(week_start, week_start + timedelta(days=6), types)

    doc_filter = [
        Document.created_at >= start,
        Document.created_at < end,
        func.cardinality(Document.topics) > 0,
        document_in_force(end.date()),
    ]
    if types:
        doc_filter.append(
            or_(
                func.cardinality(Document.applies_to) == 0,
                Document.applies_to.overlap(types),
                Document.applies_to_confirmed.is_(False),
            )
        )
    recent_doc = week_start - timedelta(days=RECENT_DOCUMENT_DAYS)
    for doc in s.scalars(
        select(Document).where(*doc_filter).order_by(Document.issued_on.desc().nulls_last())
    ):
        if doc.issued_on is not None and doc.issued_on < recent_doc:
            d.older_documents += 1
            continue
        item = NewDocument(
            doc.id,
            doc.title,
            doc.ref_no,
            doc.doc_type,
            doc.issued_on,
            doc.url,
            not doc.applies_to_confirmed,
        )
        # With no business type every document is relevant, checked or not.
        (d.unchecked if item.applies_unconfirmed and types else d.documents).append(item)

    target = aliased(Document)
    recent_from = week_start - timedelta(days=RECENT_CHANGE_DAYS)
    rows = s.execute(
        select(Amendment, target.title)
        .join(target, target.id == Amendment.target_document_id)
        .where(
            Amendment.status == ReviewStatus.APPROVED.value,
            Amendment.reviewed_at >= start,
            Amendment.reviewed_at < end,
        )
        .order_by(Amendment.effective_from.desc().nulls_last(), Amendment.id)
    ).all()
    for a, title in rows:
        if a.effective_from is not None and a.effective_from < recent_from:
            d.older_changes += 1
            continue
        d.changes.append(
            Change(
                a.target_document_id,  # type: ignore[arg-type]
                title,
                a.target_para_no,
                a.action,
                a.effective_from,
                a.source_ref_text,
                a.resulting_paragraph_id or a.target_paragraph_id,
            )
        )

    for ob, para in s.execute(
        select(Obligation, Paragraph)
        .join(Paragraph, Paragraph.id == Obligation.paragraph_id)
        .join(Document, Document.id == Paragraph.document_id)
        .where(
            applies_clause(types),
            document_in_force(end.date()),
            Obligation.reviewed_at >= start,
            Obligation.reviewed_at < end,
        )
        .order_by(Paragraph.document_id, Paragraph.position)
    ).all():
        d.obligations.append(
            NewObligation(
                ob.id,
                para.document_id,
                para.para_no,
                para.id,
                ob.actor,
                ob.action,
                ob.deadline_text,
            )
        )
    return d


# --- email rendering ---------------------------------------------------------------------

INK, SOFT, PAPER, SHEET = "#1e2a3a", "#4a5668", "#eef2ec", "#f8faf6"
STAMP, TEAL, RED = "#5a3e9e", "#2e6f6a", "#b3262e"
ACTIONS = {"amend": "Amended", "substitute": "Replaced", "insert": "Inserted", "delete": "Deleted"}


def _fmt(d: date | None) -> str:
    return f"{d.day} {d.strftime('%b %Y')}" if d else "date not stated"


def subject(d: Digest) -> str:
    return f"RegLens weekly: {d.summary().rstrip('.')} ({_fmt(d.week_start)})"


UNCHECKED_TITLE = "Also published, not yet checked for your business"


def history_note(d: Digest) -> str:
    bits = []
    if d.older_documents:
        bits.append(f"{d.older_documents} older RBI documents")
    if d.older_changes:
        bits.append(f"{d.older_changes} past rule changes")
    return (
        " and ".join(bits) + " were added to RegLens's history this week, so answers about "
        "earlier dates are more complete. They aren't new rules."
    )


def render_text(d: Digest, site: str, stop_url: str | None = None) -> str:
    lines = [
        f"RegLens weekly digest, {_fmt(d.week_start)} to {_fmt(d.week_end)}",
        f"For {audience(d.business_types)}",
        "",
        d.summary(),
        "",
    ]
    for title, docs in (
        ("New documents", d.documents),
        (UNCHECKED_TITLE, d.unchecked),
    ):
        if docs:
            lines.append(title)
            for doc in docs:
                lines.append(f"- {doc.title} ({doc.ref_no or doc.doc_type}, {_fmt(doc.issued_on)})")
                lines.append(f"  {doc.url}")
            lines.append("")
    if d.changes:
        lines.append("Rule changes")
        for c in d.changes:
            lines.append(
                f"- {ACTIONS.get(c.action, c.action)} paragraph {c.para_no or '?'} of "
                f"{c.document_title}, in force from {_fmt(c.effective_from)}"
            )
            lines.append(f"  {site}/documents/{c.document_id}?para={c.paragraph_id or ''}")
        lines.append("")
    if d.older_changes or d.older_documents:
        lines += [history_note(d), ""]
    if d.obligations:
        lines.append("New obligations")
        for o in d.obligations:
            deadline = f" ({o.deadline_text})" if o.deadline_text else ""
            lines.append(f"- {o.action}{deadline} [paragraph {o.para_no}]")
        lines.append(f"  Track them: {site}/tracker")
        lines.append("")
    lines += [
        DISCLAIMER,
        f"Stop these emails: {stop_url or site + '/org'}",
    ]
    return "\n".join(lines)


def render_html(d: Digest, site: str, stop_url: str | None = None) -> str:
    e = escape

    def section(title: str, color: str, body: str) -> str:
        return (
            f'<h2 style="margin:28px 0 8px;font:700 15px/1.3 Arial,sans-serif;color:{color}">'
            f"{e(title)}</h2>{body}"
        )

    def item(main: str, meta: str, href: str | None = None) -> str:
        link = (
            f'<a href="{e(href)}" style="color:{TEAL};text-decoration:underline">{main}</a>'
            if href
            else main
        )
        return (
            f'<p style="margin:0 0 12px;font:16px/1.5 Georgia,serif;color:{INK}">{link}'
            f'<br><span style="font:13px/1.4 Arial,sans-serif;color:{SOFT}">{meta}</span></p>'
        )

    def docs(items: list[NewDocument]) -> str:
        return "".join(
            item(
                e(doc.title),
                e(f"{doc.ref_no or doc.doc_type}, issued {_fmt(doc.issued_on)}"),
                doc.url,
            )
            for doc in items
        )

    parts = []
    if d.documents:
        parts.append(section("New documents", STAMP, docs(d.documents)))
    if d.unchecked:
        parts.append(section(UNCHECKED_TITLE, SOFT, docs(d.unchecked)))
    if d.changes:
        parts.append(
            section(
                "Rule changes",
                RED,
                "".join(
                    item(
                        e(f"{ACTIONS.get(c.action, c.action)} paragraph {c.para_no or '?'}"),
                        e(f"{c.document_title}, in force from {_fmt(c.effective_from)}")
                        + (e(f", {c.source}") if c.source else ""),
                        f"{site}/documents/{c.document_id}?para={c.paragraph_id or ''}",
                    )
                    for c in d.changes
                ),
            )
        )
    if d.older_changes or d.older_documents:
        parts.append(
            f'<p style="margin-top:24px;font:14px/1.5 Arial,sans-serif;color:{SOFT}">'
            f"{e(history_note(d))}</p>"
        )
    if d.obligations:
        parts.append(
            section(
                "New obligations",
                TEAL,
                "".join(
                    item(
                        e(o.action),
                        e(
                            f"{o.actor}, paragraph {o.para_no}"
                            + (f", {o.deadline_text}" if o.deadline_text else "")
                        ),
                        f"{site}/documents/{o.document_id}?para={o.paragraph_id}",
                    )
                    for o in d.obligations
                )
                + f'<p style="font:14px Arial,sans-serif"><a href="{e(site)}/tracker" '
                f'style="color:{STAMP}">Assign them in your tracker</a></p>',
            )
        )

    return f"""<!doctype html>
<html lang="en"><body style="margin:0;padding:0;background:{PAPER}">
<div style="max-width:620px;margin:0 auto;padding:28px 20px">
  <p style="margin:0;font:700 20px Arial,sans-serif;color:{INK}">RegLens</p>
  <p style="margin:2px 0 0;font:13px Arial,sans-serif;color:{SOFT}">
    Week of {e(_fmt(d.week_start))} to {e(_fmt(d.week_end))}, for {e(audience(d.business_types))}
  </p>
  <div style="margin-top:18px;background:{SHEET};border:1px solid #d6ddd3;border-radius:14px;
    padding:22px 24px;border-left:4px solid {STAMP}">
    <p style="margin:0;font:700 19px/1.35 Arial,sans-serif;color:{INK}">{e(d.summary())}</p>
    {"".join(parts)}
  </div>
  <p style="margin:20px 0 0;font:12px/1.5 Arial,sans-serif;color:{SOFT}">{e(DISCLAIMER)}</p>
  <p style="margin:8px 0 0;font:12px Arial,sans-serif;color:{SOFT}">
    You get this because you belong to an organisation on RegLens.
    <a href="{e(stop_url or site + "/org")}" style="color:{SOFT}">Stop these emails</a>
  </p>
</div></body></html>"""
