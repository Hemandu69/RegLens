"""Sign-in sync, organisations, invites and per-organisation history, through the API."""

import time
import uuid
from collections.abc import Iterator
from datetime import date
from uuid import UUID

import pytest
from fastapi.testclient import TestClient
from pydantic import SecretStr
from sqlalchemy import delete
from sqlalchemy.orm import Session, sessionmaker

from reglens_api.auth import sign
from reglens_api.main import app, get_factory, get_session
from reglens_core.config import settings
from reglens_core.db.models import Organisation, Question, User

SECRET = "test-internal-secret"


def token(**payload: object) -> dict[str, str]:
    body = {"exp": int(time.time()) + 120, **payload}
    return {"X-RegLens-User": sign(body, SECRET.encode())}


def system() -> dict[str, str]:
    return token(sys=True)


def as_user(user_id: str, org: str | None = None) -> dict[str, str]:
    return token(sub=user_id, org=org)


@pytest.fixture
def client(
    session_factory: sessionmaker[Session], monkeypatch: pytest.MonkeyPatch
) -> Iterator[TestClient]:
    monkeypatch.setattr(settings, "internal_api_secret", SecretStr(SECRET))
    app.dependency_overrides[get_factory] = lambda: session_factory

    def session() -> Iterator[Session]:
        with session_factory() as s:
            yield s

    app.dependency_overrides[get_session] = session
    yield TestClient(app)
    app.dependency_overrides.clear()
    with session_factory.begin() as s:
        s.execute(delete(Organisation).where(Organisation.slug.like("test-%")))
        s.execute(delete(User).where(User.email.like("%@example.test")))


def sync(client: TestClient, email: str, name: str | None = None) -> str:
    res = client.post("/internal/users/sync", json={"email": email, "name": name}, headers=system())
    assert res.status_code == 200, res.text
    return res.json()["user_id"]


def unique_email() -> str:
    return f"{uuid.uuid4().hex[:10]}@example.test"


def test_sync_needs_the_system_token(client: TestClient) -> None:
    body = {"email": unique_email()}
    assert client.post("/internal/users/sync", json=body).status_code == 403
    user_id = sync(client, body["email"])
    # A user token is not a system token.
    res = client.post("/internal/users/sync", json=body, headers=as_user(user_id))
    assert res.status_code == 403


def test_sync_is_idempotent_and_case_insensitive(client: TestClient) -> None:
    email = unique_email()
    first = sync(client, email, "Asha")
    assert sync(client, email.upper()) == first


def test_me_needs_a_valid_token(client: TestClient) -> None:
    assert client.get("/me").status_code == 401
    bad = {"X-RegLens-User": sign({"sub": str(uuid.uuid4()), "exp": int(time.time()) + 60}, b"x")}
    assert client.get("/me", headers=bad).status_code == 401


def test_create_join_and_member_permissions(client: TestClient) -> None:
    admin = sync(client, unique_email(), "Admin")
    member = sync(client, unique_email(), "Member")
    outsider = sync(client, unique_email(), "Outsider")

    res = client.post(
        "/orgs",
        json={"name": "Test Lending Co", "business_types": ["digital_lender"]},
        headers=as_user(admin),
    )
    assert res.status_code == 201, res.text
    org = res.json()
    assert org["role"] == "admin" and org["slug"].startswith("test-lending-co")
    code = org["invite_code"]
    assert code

    joined = client.post("/orgs/join", json={"invite_code": code}, headers=as_user(member)).json()
    assert joined["role"] == "member"
    assert joined["invite_code"] is None  # only admins see the code

    org_id = org["org_id"]
    me = client.get("/me", headers=as_user(member)).json()
    assert [o["org_id"] for o in me["organisations"]] == [org_id]

    # Members can read; only admins rotate the invite; outsiders get nothing.
    assert client.get(f"/orgs/{org_id}", headers=as_user(member)).status_code == 200
    assert client.post(f"/orgs/{org_id}/invite", headers=as_user(member)).status_code == 403
    assert client.get(f"/orgs/{org_id}", headers=as_user(outsider)).status_code == 403
    assert client.get(f"/orgs/{org_id}/history", headers=as_user(outsider)).status_code == 403

    rotated = client.post(f"/orgs/{org_id}/invite", headers=as_user(admin)).json()
    assert rotated["invite_code"] != code
    old = client.post("/orgs/join", json={"invite_code": code}, headers=as_user(outsider))
    assert old.status_code == 404


def test_history_shows_only_the_organisations_own_questions(
    client: TestClient, session_factory: sessionmaker[Session]
) -> None:
    alice = sync(client, unique_email())
    bob = sync(client, unique_email())
    org_a = client.post("/orgs", json={"name": "Test Org A"}, headers=as_user(alice)).json()
    org_b = client.post("/orgs", json={"name": "Test Org B"}, headers=as_user(bob)).json()
    with session_factory.begin() as s:
        s.add(Question(org_id=UUID(org_a["org_id"]), query="KYC records?", as_of=date(2026, 1, 1)))
        s.add(
            Question(org_id=UUID(org_b["org_id"]), query="Bob's question", as_of=date(2026, 1, 1))
        )

    rows = client.get(f"/orgs/{org_a['org_id']}/history", headers=as_user(alice)).json()
    assert [r["query"] for r in rows] == ["KYC records?"]
    assert rows[0]["status"] is None and rows[0]["claims"] == 0


def test_admin_sets_business_types_and_users_toggle_the_digest(client: TestClient) -> None:
    admin = sync(client, unique_email())
    member = sync(client, unique_email())
    org = client.post("/orgs", json={"name": "Test Types"}, headers=as_user(admin)).json()
    client.post("/orgs/join", json={"invite_code": org["invite_code"]}, headers=as_user(member))
    url = f"/orgs/{org['org_id']}"
    body = {"business_types": ["ppi_issuer", "bank", "bank"]}
    assert client.patch(url, json=body, headers=as_user(member)).status_code == 403
    res = client.patch(url, json=body, headers=as_user(admin))
    assert res.json()["business_types"] == ["bank", "ppi_issuer"]
    assert (
        client.patch(url, json={"business_types": ["casino"]}, headers=as_user(admin)).status_code
        == 422
    )

    assert client.get("/me", headers=as_user(member)).json()["digest"] is True
    off = client.put("/me/digest", json={"enabled": False}, headers=as_user(member)).json()
    assert off["digest"] is False


def test_admin_health_is_for_admin_emails_only(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    admin_email, other_email = unique_email(), unique_email()
    admin, other = sync(client, admin_email), sync(client, other_email)
    monkeypatch.setattr(settings, "admin_emails", f" {admin_email.upper()} , nobody@example.test")
    assert client.get("/admin/health").status_code == 401
    assert client.get("/admin/health", headers=as_user(other)).status_code == 403
    res = client.get("/admin/health", headers=as_user(admin))
    assert res.status_code == 200, res.text
    body = res.json()
    assert {"imports", "review", "index", "questions", "llm_today", "evals"} <= set(body)
    assert "query" not in res.text  # counts only, never question text
    assert client.get("/me", headers=as_user(admin)).json()["is_admin"] is True
    assert client.get("/me", headers=as_user(other)).json()["is_admin"] is False
