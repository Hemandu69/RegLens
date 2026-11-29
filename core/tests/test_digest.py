"""The weekly digest: what goes in, who gets it, and that a week is never sent twice."""

import uuid
from collections.abc import Iterator
from datetime import UTC, date, datetime, timedelta

import pytest
from sqlalchemy import delete
from sqlalchemy.orm import Session, sessionmaker

from reglens_core import digest
from reglens_core.db.models import (
    Amendment,
    Document,
    Obligation,
    Organisation,
    OrgMembership,
    Paragraph,
    User,
)
from reglens_core.digest_job import recipients, send_weekly
from reglens_core.mailer import FileMailer, MailError, Message

WEEK = date(2026, 11, 23)  # a Monday
IN_WEEK = datetime(2026, 11, 25, 6, 0, tzinfo=UTC)
BEFORE = datetime(2026, 11, 10, 6, 0, tzinfo=UTC)


class FakeMailer:
    name = "fake"

    def __init__(self, fail_for: str | None = None) -> None:
        self.sent: list[Message] = []
        self.fail_for = fail_for

    def send(self, m: Message) -> None:
        if m.to == self.fail_for:
            raise MailError("SMTP send failed: SMTPAuthenticationError")
        self.sent.append(m)


@pytest.fixture
def world(session_factory: sessionmaker[Session]) -> Iterator[dict[str, object]]:
    tag = uuid.uuid4().hex[:6]
    with session_factory.begin() as s:

        def doc(
            title: str, issued: date, created: datetime, applies: list[str], ok: bool
        ) -> Document:
            d = Document(
                title=title, doc_type="circular", url=f"https://www.rbi.org.in/{tag}/{title}",
                topics=["kyc"], issued_on=issued, applies_to=applies,
                applies_to_confirmed=ok, created_at=created,
            )  # fmt: skip
            s.add(d)
            s.flush()
            return d

        md = doc("KYC MD", date(2016, 2, 25), BEFORE, [], True)
        doc("New PA circular", date(2026, 11, 24), IN_WEEK, ["payment_aggregator"], True)
        doc("Bank-only circular", date(2026, 11, 24), IN_WEEK, ["bank"], True)
        doc("Unchecked notification", date(2026, 11, 27), IN_WEEK, [], False)
        doc("Backfilled 2021 circular", date(2021, 5, 10), IN_WEEK, [], True)
        doc("Last week's circular", date(2026, 11, 12), BEFORE, [], True)

        p = Paragraph(
            document_id=md.id, para_no="38", position=0, effective_from=date(2016, 2, 25),
            text="REs shall update KYC every two years.",
        )  # fmt: skip
        s.add(p)
        s.flush()
        for eff in (date(2026, 11, 20), date(2019, 1, 1)):
            s.add(
                Amendment(
                    origin="manual", target_document_id=md.id, target_para_no="38",
                    action="amend", effective_from=eff, status="approved",
                    extracted_by="manual", reviewed_at=IN_WEEK,
                    fingerprint=f"{tag}-{eff}", source_ref_text="circular dated {eff}",
                )
            )  # fmt: skip
        s.add(
            Obligation(
                paragraph_id=p.id, actor="Regulated entities",
                action="Update KYC <every> two years",
                applies_to=[], status="approved", extracted_by="rule", reviewed_at=IN_WEEK,
                fingerprint=f"{tag}-ob",
            )
        )  # fmt: skip

        def person(email: str, opt_out: bool = False) -> User:
            u = User(email=f"{email}-{tag}@example.test", digest_opt_out=opt_out)
            s.add(u)
            s.flush()
            return u

        pa_org = Organisation(
            name="PA", slug=f"test-pa-{tag}", business_types=["payment_aggregator"]
        )
        all_org = Organisation(name="All", slug=f"test-all-{tag}", business_types=[])
        s.add_all([pa_org, all_org])
        s.flush()
        asha, ravi, quiet = person("asha"), person("ravi"), person("quiet", opt_out=True)
        s.add_all(
            [
                OrgMembership(org_id=pa_org.id, user_id=asha.id),
                OrgMembership(org_id=pa_org.id, user_id=ravi.id),
                OrgMembership(org_id=all_org.id, user_id=ravi.id),
                OrgMembership(org_id=pa_org.id, user_id=quiet.id),
            ]
        )
        emails = {"asha": asha.email, "ravi": ravi.email, "quiet": quiet.email}
    yield {"tag": tag, **emails}
    with session_factory.begin() as s:
        s.execute(delete(Document).where(Document.url.like(f"%/{tag}/%")))
        s.execute(delete(Organisation).where(Organisation.slug.like(f"test-%-{tag}")))
        s.execute(delete(User).where(User.email.like(f"%-{tag}@example.test")))


def test_digest_for_a_payment_aggregator(
    session_factory: sessionmaker[Session], world: dict
) -> None:  # type: ignore[type-arg]
    with session_factory() as s:
        d = digest.build(s, WEEK, ["payment_aggregator"])
    assert [x.title for x in d.documents] == ["New PA circular"]
    assert [x.title for x in d.unchecked] == ["Unchecked notification"]  # shown, not guessed away
    assert d.older_documents == 1  # the 2021 backfill is counted, not listed as news
    assert [c.effective_from for c in d.changes] == [date(2026, 11, 20)]
    assert d.older_changes == 1
    assert len(d.obligations) == 1
    assert d.summary() == (
        "2 new RBI documents, 1 paragraph changed and 1 new obligation for payment aggregators."
    )


def test_digest_for_everyone_and_html_is_escaped(
    session_factory: sessionmaker[Session],
    world: dict,  # type: ignore[type-arg]
) -> None:
    with session_factory() as s:
        d = digest.build(s, WEEK, [])
    assert {x.title for x in d.documents} == {
        "New PA circular",
        "Bank-only circular",
        "Unchecked notification",
    }
    html = digest.render_html(d, "https://reglens.example")
    assert "Update KYC &lt;every&gt; two years" in html
    assert "not legal advice" in html and "https://reglens.example/org" in html


def test_weeks_start_on_monday(session_factory: sessionmaker[Session]) -> None:
    with session_factory() as s, pytest.raises(ValueError):
        digest.build(s, WEEK + timedelta(days=1), [])
    assert digest.last_full_week(date(2026, 11, 30)) == WEEK  # Monday morning: last week
    assert digest.last_full_week(date(2026, 11, 29)) == date(2026, 11, 16)  # Sunday: not over


def test_recipients_merge_organisations_and_respect_opt_out(
    session_factory: sessionmaker[Session],
    world: dict,  # type: ignore[type-arg]
) -> None:
    with session_factory() as s:
        people = recipients(s)
    assert people[world["asha"]] == ["payment_aggregator"]
    assert people[world["ravi"]] == []  # one of Ravi's organisations wants everything
    assert world["quiet"] not in people


def test_send_once_per_week_and_log_failures(
    session_factory: sessionmaker[Session],
    world: dict,  # type: ignore[type-arg]
) -> None:
    mailer = FakeMailer(fail_for=world["ravi"])
    run = send_weekly(session_factory, mailer, WEEK, site="https://reglens.example")
    mine = [m for m in mailer.sent if world["tag"] in m.to]
    assert [m.to for m in mine] == [world["asha"]]
    assert run.failed >= 1 and "SMTPAuthenticationError" in run.errors[0]
    assert world["ravi"] not in run.errors[0]  # no addresses in logs

    again = send_weekly(session_factory, FakeMailer(), WEEK)
    assert again.skipped_already_sent
    forced = send_weekly(session_factory, FakeMailer(), WEEK, force=True)
    assert not forced.skipped_already_sent and forced.sent >= 2


def test_file_backend_is_a_dry_run(
    session_factory: sessionmaker[Session],
    world: dict,  # type: ignore[type-arg]
    tmp_path,  # type: ignore[no-untyped-def]
) -> None:
    mailer = FileMailer(tmp_path)
    send_weekly(session_factory, mailer, WEEK)
    send_weekly(session_factory, mailer, WEEK)  # dry runs never block the real send
    assert len(list(tmp_path.glob("*.html"))) >= 2
