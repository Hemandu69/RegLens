"""Following paragraphs: personal lists, and one alert per approved change to what you follow."""

import time
import uuid
from collections.abc import Iterator
from dataclasses import dataclass
from datetime import date

import pytest
from fastapi.testclient import TestClient
from pydantic import SecretStr
from sqlalchemy import delete
from sqlalchemy.orm import Session, sessionmaker

from reglens_api.auth import sign
from reglens_api.main import app, get_factory
from reglens_core.config import settings
from reglens_core.db.models import Amendment, Document, Paragraph, User
from reglens_core.mailer import Message
from reglens_core.watch import covers, send_change_alerts

SECRET = "test-internal-secret"


def as_user(uid: str) -> dict[str, str]:
    payload = {"exp": int(time.time()) + 120, "sub": uid, "org": None}
    return {"X-RegLens-User": sign(payload, SECRET.encode())}


@dataclass
class World:
    client: TestClient
    factory: sessionmaker[Session]
    asha: str
    ravi: str
    doc: int
    p42: int
    p42_1: int


@pytest.fixture
def world(
    session_factory: sessionmaker[Session], monkeypatch: pytest.MonkeyPatch
) -> Iterator[World]:
    monkeypatch.setattr(settings, "internal_api_secret", SecretStr(SECRET))
    app.dependency_overrides[get_factory] = lambda: session_factory
    with session_factory.begin() as s:
        users = [
            User(email=f"{n}-{uuid.uuid4().hex[:6]}@watch.example.test", name=n)
            for n in ("Asha", "Ravi")
        ]
        s.add_all(users)
        d = Document(
            title="NBFC KYC Directions",
            doc_type="master_direction",
            url=f"https://example.test/{uuid.uuid4().hex}",
            topics=["kyc"],
        )
        s.add(d)
        s.flush()
        paras = [
            Paragraph(
                document_id=d.id, para_no=n, text=t, position=i, effective_from=date(2025, 11, 28)
            )
            for i, (n, t) in enumerate(
                [("42", "Periodic updation."), ("42(1)", "Every two years for high risk.")]
            )
        ]
        s.add_all(paras)
        s.flush()
        w = World(
            TestClient(app),
            session_factory,
            str(users[0].id),
            str(users[1].id),
            d.id,
            paras[0].id,
            paras[1].id,
        )
    yield w
    app.dependency_overrides.clear()
    with session_factory.begin() as s:
        s.execute(delete(Amendment).where(Amendment.target_document_id == w.doc))
        s.execute(delete(Document).where(Document.id == w.doc))
        s.execute(delete(User).where(User.email.like("%@watch.example.test")))


def test_covers() -> None:
    assert covers("", "5(1)(ii)") and covers("42", "42(1)(a)") and covers("5.2", "5.2.1")
    assert not covers("4", "42") and not covers("42(1)", "42")


def test_follow_list_and_unfollow_are_personal(world: World) -> None:
    c = world.client
    assert c.get("/me/watches").status_code == 401  # signed in only
    res = c.post(
        "/me/watches", json={"document_id": world.doc, "para_no": "42"}, headers=as_user(world.asha)
    )
    assert res.status_code == 200, res.text
    item = res.json()
    assert item["para_no"] == "42" and item["text"] == "Periodic updation."
    again = c.post(
        "/me/watches", json={"document_id": world.doc, "para_no": "42"}, headers=as_user(world.asha)
    )
    assert again.json()["id"] == item["id"]  # following twice is one follow
    bad = c.post(
        "/me/watches", json={"document_id": world.doc, "para_no": "99"}, headers=as_user(world.asha)
    )
    assert bad.status_code == 404

    assert c.get("/me/watches", headers=as_user(world.ravi)).json() == []  # not Ravi's
    c.delete(f"/me/watches/{item['id']}", headers=as_user(world.ravi))  # Ravi can't remove it
    assert len(c.get("/me/watches", headers=as_user(world.asha)).json()) == 1
    c.delete(f"/me/watches/{item['id']}", headers=as_user(world.asha))
    assert c.get("/me/watches", headers=as_user(world.asha)).json() == []


def test_approved_changes_alert_followers_once(world: World) -> None:
    c = world.client
    c.post(
        "/me/watches", json={"document_id": world.doc, "para_no": "42"}, headers=as_user(world.asha)
    )
    c.post(
        "/me/watches", json={"document_id": world.doc, "para_no": "43"}, headers=as_user(world.ravi)
    )
    with world.factory.begin() as s:
        s.get_one(Paragraph, world.p42_1).effective_to = date(2026, 12, 1)
        new = Paragraph(
            document_id=world.doc,
            para_no="42(1)",
            text="Every year for high risk.",
            position=1,
            effective_from=date(2026, 12, 1),
        )
        s.add(new)
        s.flush()
        for status in ("approved", "pending_review"):
            s.add(
                Amendment(
                    origin="circular",
                    action="substitute",
                    extracted_by="rule",
                    status=status,
                    fingerprint=uuid.uuid4().hex,
                    source_ref_text="RBI/2026-27/1",
                    target_document_id=world.doc,
                    target_para_no="42(1)",
                    target_paragraph_id=world.p42_1,
                    resulting_paragraph_id=new.id,
                    effective_from=date(2026, 12, 1),
                )
            )

    sent: list[Message] = []
    out = send_change_alerts(
        world.factory, lambda m: sent.append(m) or True, "https://reglens.example"
    )
    mine = [m for m in sent if "Asha" in m.to or m.to.startswith("Asha")]
    assert out["emails"] >= 1 and len(mine) == 1  # Asha follows 42, which covers 42(1)
    assert "Every two years" in mine[0].html and "Every year for high risk" in mine[0].html
    assert not [m for m in sent if m.to.startswith("Ravi")]  # follows 43 only; pending isn't sent

    sent.clear()
    send_change_alerts(world.factory, lambda m: sent.append(m) or True, "https://reglens.example")
    assert not [m for m in sent if m.to.startswith("Asha")]  # never twice
