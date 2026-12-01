"""The obligations tracker: what an organisation sees, and that its notes stay its own."""

import base64
import time
import uuid
from collections.abc import Iterator
from dataclasses import dataclass
from datetime import date

import pytest
from fastapi.testclient import TestClient
from pydantic import SecretStr
from sqlalchemy import delete, select
from sqlalchemy.orm import Session, sessionmaker

from reglens_api.auth import sign
from reglens_api.main import app, get_factory
from reglens_core.config import settings
from reglens_core.db.models import (
    Document,
    Obligation,
    Organisation,
    OrgMembership,
    OrgObligation,
    Paragraph,
    User,
)

SECRET = "test-internal-secret"


def headers(**payload: object) -> dict[str, str]:
    return {"X-RegLens-User": sign({"exp": int(time.time()) + 120, **payload}, SECRET.encode())}


@dataclass
class World:
    client: TestClient
    alice: str  # admin of the payment aggregator
    bob: str  # member of the same organisation
    carol: str  # admin of another organisation
    pa_org: str
    other_org: str
    everyone: int  # obligation that binds every regulated entity
    banks_only: int
    pending: int
    old_para: int
    factory: sessionmaker[Session]


@pytest.fixture
def world(
    session_factory: sessionmaker[Session], monkeypatch: pytest.MonkeyPatch
) -> Iterator[World]:
    monkeypatch.setattr(settings, "internal_api_secret", SecretStr(SECRET))
    monkeypatch.setattr(
        settings, "data_encryption_key", SecretStr(base64.b64encode(b"k" * 32).decode())
    )
    app.dependency_overrides[get_factory] = lambda: session_factory
    client = TestClient(app)

    def user(name: str) -> str:
        res = client.post(
            "/internal/users/sync",
            json={"email": f"{uuid.uuid4().hex[:8]}@example.test", "name": name},
            headers=headers(sys=True),
        )
        return res.json()["user_id"]

    alice, bob, carol = user("Alice"), user("Bob"), user("Carol")
    pa = client.post(
        "/orgs",
        json={"name": "Test PayCo", "business_types": ["payment_aggregator"]},
        headers=headers(sub=alice),
    ).json()
    client.post("/orgs/join", json={"invite_code": pa["invite_code"]}, headers=headers(sub=bob))
    other = client.post("/orgs", json={"name": "Test Other"}, headers=headers(sub=carol)).json()

    with session_factory.begin() as s:
        d = Document(
            title="Master Direction - KYC",
            doc_type="master_direction",
            url=f"https://www.rbi.org.in/x/{uuid.uuid4().hex}",
            topics=["kyc"],
        )
        s.add(d)
        s.flush()

        def para(no: str, text: str, frm: date, to: date | None = None) -> Paragraph:
            p = Paragraph(
                document_id=d.id, para_no=no, position=len(no), effective_from=frm,
                effective_to=to, text=text,
            )  # fmt: skip
            s.add(p)
            s.flush()
            return p

        old = para("38", "Update KYC every ten years.", date(2016, 2, 25), date(2023, 4, 28))
        para("38", "Update KYC every eight years.", date(2023, 4, 28))
        p46 = para("46(b)", "REs shall preserve records for five years.", date(2016, 2, 25))
        p23 = para("23(a)", "Banks shall obtain a photograph.", date(2016, 2, 25))

        def ob(p: Paragraph, actor: str, applies: list[str], status: str) -> int:
            o = Obligation(
                paragraph_id=p.id, actor=actor, action=p.text, applies_to=applies,
                status=status, extracted_by="rule", fingerprint=uuid.uuid4().hex,
            )  # fmt: skip
            s.add(o)
            s.flush()
            return o.id

        everyone = ob(p46, "Regulated entities", [], "approved")
        banks = ob(p23, "Banks", ["bank"], "approved")
        pending = ob(p46, "Regulated entities", [], "pending_review")
        ob(old, "Regulated entities", [], "approved")
        doc_id, old_id = d.id, old.id

    yield World(
        client,
        alice,
        bob,
        carol,
        pa["org_id"],
        other["org_id"],
        everyone,
        banks,
        pending,
        old_id,
        session_factory,
    )
    app.dependency_overrides.clear()
    with session_factory.begin() as s:
        s.execute(delete(Document).where(Document.id == doc_id))
        s.execute(delete(Organisation).where(Organisation.slug.like("test-%")))
        s.execute(delete(User).where(User.email.like("%@example.test")))


def _tracker(w: World, user: str, org: str) -> dict:  # type: ignore[type-arg]
    res = w.client.get(f"/orgs/{org}/obligations", headers=headers(sub=user))
    assert res.status_code == 200, res.text
    return res.json()


def test_only_approved_obligations_for_the_business(world: World) -> None:
    t = _tracker(world, world.alice, world.pa_org)
    ids = {i["obligation_id"] for i in t["items"]}
    assert world.everyone in ids
    assert world.banks_only not in ids  # a payment aggregator isn't bound by bank-only rules
    assert world.pending not in ids  # nothing unreviewed reaches a tracker
    assert t["counts"]["todo"] == len(t["items"])

    # An organisation that hasn't said what it is sees bank obligations too.
    other = _tracker(world, world.carol, world.other_org)
    assert world.banks_only in {i["obligation_id"] for i in other["items"]}


def test_amended_paragraph_is_flagged_not_hidden(world: World) -> None:
    items = _tracker(world, world.alice, world.pa_org)["items"]
    old = next(i for i in items if i["paragraph_id"] == world.old_para)
    assert old["paragraph_changed"] is True
    assert old["current_paragraph_id"] not in (None, world.old_para)


def test_members_update_and_notes_stay_in_the_organisation(world: World) -> None:
    url = f"/orgs/{world.pa_org}/obligations/{world.everyone}"
    res = world.client.put(
        url,
        json={"status": "in_progress", "owner_user_id": world.bob, "notes": "Ask ops for the log"},
        headers=headers(sub=world.bob),
    )
    assert res.status_code == 200, res.text
    item = res.json()
    assert item["status"] == "in_progress" and item["owner_name"] == "Bob"
    assert item["notes"] == "Ask ops for the log"
    with world.factory() as s:  # stored encrypted when a key is set (see the fixture)
        stored = s.scalar(
            select(OrgObligation.notes).where(
                OrgObligation.obligation_id == world.everyone,
                OrgObligation.org_id == uuid.UUID(world.pa_org),
            )
        )
    assert stored and stored.startswith("enc:v1:") and "ops" not in stored

    # Partial update keeps the rest; null clears the owner.
    res = world.client.put(url, json={"owner_user_id": None}, headers=headers(sub=world.alice))
    assert res.json()["owner_user_id"] is None and res.json()["status"] == "in_progress"

    other = _tracker(world, world.carol, world.other_org)["items"]
    mine = next(i for i in other if i["obligation_id"] == world.everyone)
    assert mine["notes"] is None and mine["status"] == "todo"


def test_permissions(world: World) -> None:
    url = f"/orgs/{world.pa_org}/obligations/{world.everyone}"
    assert world.client.get(f"/orgs/{world.pa_org}/obligations").status_code == 401
    outsider = headers(sub=world.carol)
    assert (
        world.client.get(f"/orgs/{world.pa_org}/obligations", headers=outsider).status_code == 403
    )
    assert world.client.put(url, json={"status": "done"}, headers=outsider).status_code == 403
    # The owner must belong to the organisation.
    bad_owner = world.client.put(
        url, json={"owner_user_id": world.carol}, headers=headers(sub=world.alice)
    )
    assert bad_owner.status_code == 422
    # Bank-only and unreviewed obligations can't be written into this tracker.
    for ob in (world.banks_only, world.pending):
        res = world.client.put(
            f"/orgs/{world.pa_org}/obligations/{ob}",
            json={"status": "done"},
            headers=headers(sub=world.alice),
        )
        assert res.status_code == 404
    assert world.client.put(url, json={}, headers=headers(sub=world.alice)).status_code == 422


def test_due_dates_feed_a_private_calendar(world: World) -> None:
    from reglens_api.routes_calendar import _fold, build_ics, calendar_token

    c, alice = world.client, headers(sub=world.alice)
    base = f"/orgs/{world.pa_org}/obligations"
    items = c.get(base, headers=alice).json()["items"]
    yearly = next(i["obligation_id"] for i in items if "every ten years" in i["action"])
    item = c.put(f"{base}/{yearly}", json={"due_date": "2027-01-15"}, headers=alice).json()
    assert item["due_date"] == "2027-01-15" and item["recurrence"] == "every 10 years"
    c.put(
        f"{base}/{world.everyone}", json={"due_date": "2027-02-01", "status": "done"}, headers=alice
    )

    token = c.get(f"/orgs/{world.pa_org}/calendar-link", headers=alice).json()["token"]
    ics = c.get(f"/calendar/{token}").text
    assert ics.startswith("BEGIN:VCALENDAR\r\n") and ics.endswith("END:VCALENDAR\r\n")
    assert ics.count("BEGIN:VEVENT") == 1  # the done one is left out
    assert "DTSTART;VALUE=DATE:20270115" in ics and "RRULE:FREQ=YEARLY;INTERVAL=10" in ics
    assert "Ask ops" not in ics  # notes never leave the tracker

    assert c.get(f"/calendar/{token[:-1]}x").status_code == 404  # tampered
    carol = c.get(f"/orgs/{world.pa_org}/calendar-link", headers=headers(sub=world.carol))
    assert carol.status_code == 403  # not a member
    with world.factory.begin() as s:
        s.execute(
            delete(OrgMembership).where(
                OrgMembership.org_id == uuid.UUID(world.pa_org),
                OrgMembership.user_id == uuid.UUID(world.alice),
            )
        )
    assert c.get(f"/calendar/{token}").status_code == 404  # left the team: feed ends

    long = build_ics("A, B; C", [])
    assert "X-WR-CALNAME:A\, B\; C" in long
    assert all(len(line.encode()) <= 75 for line in _fold("x" * 300).split("\r\n"))
    assert calendar_token(uuid.uuid4(), uuid.uuid4()) != calendar_token(uuid.uuid4(), uuid.uuid4())


def test_overview_is_what_changed_for_this_person(world: World) -> None:
    from datetime import timedelta

    c, alice = world.client, headers(sub=world.alice)
    base = f"/orgs/{world.pa_org}/obligations"
    items = c.get(base, headers=alice).json()["items"]
    soon = (date.today() + timedelta(days=5)).isoformat()
    late = (date.today() - timedelta(days=2)).isoformat()
    far = (date.today() + timedelta(days=90)).isoformat()
    first, second, *_ = [i["obligation_id"] for i in items]
    c.put(f"{base}/{first}", json={"due_date": soon, "owner_user_id": world.alice}, headers=alice)
    c.put(f"{base}/{second}", json={"due_date": late}, headers=alice)
    if len(items) > 2:
        c.put(f"{base}/{items[2]['obligation_id']}", json={"due_date": far}, headers=alice)

    view = c.get("/me/overview", headers=headers(sub=world.alice, org=world.pa_org)).json()
    assert view["org"]["name"] == "Test PayCo"
    due = view["due"]
    assert [d["obligation_id"] for d in due] == [second, first]  # overdue first, far one left out
    assert due[0]["overdue"] and not due[1]["overdue"] and due[1]["mine"]
    assert view["total"] == len(items) and view["counts"]["todo"] == len(items)
    assert view["counts"]["changed"] >= 1  # the obligation on paragraph 38's old wording
    assert "notes" not in str(view)

    no_org = c.get("/me/overview", headers=headers(sub=world.carol)).json()
    assert no_org["org"] is None
    assert c.get("/me/overview").status_code == 401
