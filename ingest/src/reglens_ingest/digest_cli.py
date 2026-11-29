"""Weekly digest commands.

  reglens-ingest digest preview [--week YYYY-MM-DD] [--type bank ...]   write one to data/outbox/
  reglens-ingest digest send [--week YYYY-MM-DD] [--force]               email everyone

EMAIL_BACKEND=file (the default) only writes files, so `send` is a safe dry run until SMTP or
Resend is configured. Weeks start on Monday; the default is the last complete week.
"""

import argparse
from datetime import date

from sqlalchemy.orm import Session, sessionmaker

from reglens_core import digest
from reglens_core.config import settings
from reglens_core.db.vocab import BusinessType


def add_commands(sub: argparse._SubParsersAction) -> None:  # type: ignore[type-arg]
    dg = sub.add_parser("digest", help="the weekly change digest")
    dg_sub = dg.add_subparsers(dest="dg_cmd", required=True)
    pv = dg_sub.add_parser("preview", help="write one digest to data/outbox/")
    pv.add_argument("--week", type=date.fromisoformat, help="Monday of the week")
    pv.add_argument("--type", dest="types", nargs="*", default=[],
                    choices=[b.value for b in BusinessType])  # fmt: skip
    sd = dg_sub.add_parser("send", help="email the digest to every subscriber")
    sd.add_argument("--week", type=date.fromisoformat)
    sd.add_argument("--force", action="store_true", help="send again for a week already sent")


def run(args: argparse.Namespace, factory: sessionmaker[Session]) -> int:
    from reglens_core.digest_job import send_weekly
    from reglens_core.mailer import FileMailer, MailError, Message, make_mailer

    week = args.week or digest.last_full_week()
    if week.weekday() != 0:
        print(f"{week} is not a Monday.")
        return 1
    site = settings.site_url.rstrip("/")
    if args.dg_cmd == "preview":
        with factory() as s:
            d = digest.build(s, week, args.types)
        out = FileMailer(settings.data_dir / "outbox")
        out.send(Message("preview", digest.subject(d), digest.render_text(d, site),
                         digest.render_html(d, site)))  # fmt: skip
        print(d.summary())
        print(f"Written to {out.outbox}/ (open the .html file in a browser).")
        return 0
    try:
        mailer = make_mailer()
    except MailError as exc:
        print(f"Not sent: {exc}")
        return 1
    r = send_weekly(factory, mailer, week, force=args.force)
    if r.skipped_already_sent:
        print(f"The digest for the week of {week} was already sent. Use --force to resend.")
        return 0
    print(
        f"Week of {week}: {r.recipients} subscribers, {r.sent} sent, {r.empty} had no news, "
        f"{r.failed} failed (backend: {r.backend})"
    )
    for e in sorted(set(r.errors))[:5]:
        print(f"   ! {e}")
    return 1 if r.failed and not r.sent else 0
