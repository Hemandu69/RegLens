"""Account, organisation and contact emails: who gets what, and the limits that stop abuse."""

import time
import uuid
from collections.abc import Iterator
from datetime import UTC, datetime, timedelta

import pytest
from fastapi.testclient import TestClient
from pydantic import SecretStr
from sqlalchemy import delete, select, update
from sqlalchemy.orm import Session, sessionmaker

from reglens_api import routes_contact, routes_orgs
from reglens_api.auth import sign
from reglens_api.main import app, get_factory
from reglens_core import emails
from reglens_core.config import settings
from reglens_core.db.models import ContactMessage, Organisation, User
from reglens_core.mailer import Message

SECRET = "test-internal-secret"


def token(**payload: object) -> dict[str, str]:
    return {"X-RegLens-User": sign({"exp": int(time.time()) + 120, **payload}, SECRET.encode())}


@pytest.fixture
def client(
    session_factory: sessionmaker[Session], monkeypatch: pytest.MonkeyPatch
) -> Iterator[TestClient]:
    monkeypatch.setattr(settings, "internal_api_secret", SecretStr(SECRET))
    monkeypatch.setattr(settings, "site_url", "https://reglens.example")
    app.dependency_overrides[get_factory] = lambda: session_factory
    yield TestClient(app)
    app.dependency_overrides.clear()
    with session_factory.begin() as s:
        s.execute(delete(Organisation).where(Organisation.slug.like("test-mail-%")))
        s.execute(delete(User).where(User.email.like("%@mail.example.test")))
        s.execute(delete(ContactMessage).where(ContactMessage.email.like("%@mail.example.test")))


def sync(client: TestClient, email: str, name: str | None = None) -> str:
    res = client.post(
        "/internal/users/sync", json={"email": email, "name": name}, headers=token(sys=True)
    )
    assert res.status_code == 200, res.text
    return res.json()["user_id"]


def addr() -> str:
    return f"{uuid.uuid4().hex[:8]}@mail.example.test"


def subjects(mail: list[Message], to: str) -> list[str]:
    return [m.subject for m in mail if m.to == to]


def test_welcome_once_then_at_most_one_signin_email_a_day(
    client: TestClient,
    session_factory: sessionmaker[Session],
    _mail_in_memory: list[Message],  # noqa: PT019
) -> None:
    email = addr()
    uid = sync(client, email, "Asha Rao")
    assert subjects(_mail_in_memory, email) == ["Welcome to RegLens"]

    sync(client, email)  # signing in again within the day: no email
    assert len(subjects(_mail_in_memory, email)) == 1

    with session_factory.begin() as s:  # a day later
        s.execute(
            update(User)
            .where(User.id == uuid.UUID(uid))
            .values(last_signin_email_at=datetime.now(UTC) - timedelta(days=1))
        )
    sync(client, email)
    assert subjects(_mail_in_memory, email)[-1] == "New sign-in to RegLens"

    off = client.put("/me/signin-emails", json={"enabled": False}, headers=token(sub=uid)).json()
    assert off["signin_emails"] is False
    with session_factory.begin() as s:
        s.execute(update(User).where(User.id == uuid.UUID(uid)).values(last_signin_email_at=None))
    sync(client, email)
    assert len(subjects(_mail_in_memory, email)) == 2  # switched off: nothing more


def test_org_created_joined_and_admins_told(
    client: TestClient,
    _mail_in_memory: list[Message],  # noqa: PT019
) -> None:
    admin_email, member_email = addr(), addr()
    admin, member = sync(client, admin_email, "Admin"), sync(client, member_email, "Meera")
    org = client.post("/orgs", json={"name": "Test Mail Co"}, headers=token(sub=admin)).json()
    assert "Test Mail Co is set up on RegLens" in subjects(_mail_in_memory, admin_email)

    client.post("/orgs/join", json={"invite_code": org["invite_code"]}, headers=token(sub=member))
    assert "You've joined Test Mail Co on RegLens" in subjects(_mail_in_memory, member_email)
    assert "Meera joined Test Mail Co" in subjects(_mail_in_memory, admin_email)

    before = len(_mail_in_memory)  # joining again sends nothing new
    client.post("/orgs/join", json={"invite_code": org["invite_code"]}, headers=token(sub=member))
    assert len(_mail_in_memory) == before


def test_invitations_are_admin_only_and_capped(
    client: TestClient,
    monkeypatch: pytest.MonkeyPatch,
    _mail_in_memory: list[Message],  # noqa: PT019
) -> None:
    monkeypatch.setattr(routes_orgs, "INVITES_PER_DAY", 2)
    admin, member = sync(client, addr(), "Admin"), sync(client, addr())
    org = client.post("/orgs", json={"name": "Test Mail Invites"}, headers=token(sub=admin)).json()
    client.post("/orgs/join", json={"invite_code": org["invite_code"]}, headers=token(sub=member))
    url = f"/orgs/{org['org_id']}/invites"

    friend = addr()
    assert client.post(url, json={"email": friend}, headers=token(sub=member)).status_code == 403
    res = client.post(url, json={"email": friend.upper()}, headers=token(sub=admin))
    assert res.status_code == 202
    invite = next(m for m in _mail_in_memory if m.to == friend)
    assert org["invite_code"] in invite.text and "Accept the invitation" in invite.html
    assert client.post(url, json={"email": addr()}, headers=token(sub=admin)).status_code == 202
    assert client.post(url, json={"email": addr()}, headers=token(sub=admin)).status_code == 429
    assert (
        client.post(url, json={"email": "not-an-email"}, headers=token(sub=admin)).status_code
        == 422
    )


def test_contact_form(
    client: TestClient,
    session_factory: sessionmaker[Session],
    monkeypatch: pytest.MonkeyPatch,
    _mail_in_memory: list[Message],  # noqa: PT019
) -> None:
    monkeypatch.setattr(settings, "contact_to", "owner@mail.example.test")
    sender = addr()
    body = {"name": "Ravi", "email": sender, "message": "Does RegLens cover NBFC fair practices?"}

    bot = client.post("/contact", json={**body, "website": "http://spam"}, headers=token(anon=True))
    assert bot.status_code == 202 and _mail_in_memory == []

    assert client.post("/contact", json=body, headers=token(anon=True)).status_code == 202
    sent = _mail_in_memory[-1]
    assert sent.to == "owner@mail.example.test" and sent.reply_to == sender
    assert "NBFC fair practices" in sent.text
    with session_factory() as s:
        row = s.scalars(select(ContactMessage).where(ContactMessage.email == sender)).one()
        assert row.emailed and row.name == "Ravi"

    for _ in range(routes_contact.PER_HOUR - 1):
        client.post("/contact", json=body, headers=token(anon=True))
    assert client.post("/contact", json=body, headers=token(anon=True)).status_code == 429
    assert not any(m.to == sender for m in _mail_in_memory)  # never mails the visitor


def test_templates_escape_what_people_type() -> None:
    m = emails.joined_admin("a@b.test", "<b>Acme</b>", "<script>x</script>", "https://r.example")
    assert "<script>" not in m.html and "&lt;script&gt;" in m.html
    c = emails.contact("o@b.test", None, "v@b.test", "<img src=x onerror=alert(1)>", "https://r")
    assert "<img" not in c.html
