"""The browser review queues: admins only, and every decision is recorded."""

import time
import uuid
from collections.abc import Iterator
from dataclasses import dataclass
from datetime import date

import pytest
from fastapi.testclient import TestClient
from pydantic import SecretStr
from sqlalchemy import delete, select, text
from sqlalchemy.orm import Session, sessionmaker

from reglens_api.auth import sign
from reglens_api.main import app, get_embedder, get_factory, get_session
from reglens_core.config import settings
from reglens_core.db.models import Amendment, Chunk, Document, Obligation, Paragraph, User
from reglens_core.retrieval import HashEmbedder

SECRET = "test-internal-secret"


def headers(user: str) -> dict[str, str]:
    return {"X-RegLens-User": sign({"sub": user, "exp": int(time.time()) + 120}, SECRET.encode())}


@dataclass
class World:
    client: TestClient
    admin: str
    other: str
    doc: int
    obligations: list[int]
    amendment: int


@pytest.fixture
def world(
    session_factory: sessionmaker[Session], monkeypatch: pytest.MonkeyPatch
) -> Iterator[World]:
    tag = uuid.uuid4().hex[:8]
    admin_email = f"admin-{tag}@example.test"
    monkeypatch.setattr(settings, "internal_api_secret", SecretStr(SECRET))
    monkeypatch.setattr(settings, "admin_emails", admin_email)

    def session() -> Iterator[Session]:
        with session_factory() as s:
            yield s

    app.dependency_overrides.update(
        {get_factory: lambda: session_factory, get_session: session, get_embedder: HashEmbedder}
    )
    with session_factory.begin() as s:
        admin = User(email=admin_email)
        other = User(email=f"other-{tag}@example.test")
        d = Document(
            title="Payment Aggregator Directions", doc_type="master_direction",
            url=f"https://www.rbi.org.in/x/{tag}", topics=["payment_aggregators"],
        )  # fmt: skip
        s.add_all([admin, other, d])
        s.flush()
        paras = []
        for i, (no, body) in enumerate(
            [("6(a)", "A PA shall have a net worth of 15 crore."),
             ("8(a)", "A PA shall have a dispute resolution mechanism."),
             ("9(a)", "A PA shall put in place data security systems.")]
        ):  # fmt: skip
            p = Paragraph(document_id=d.id, para_no=no, position=i, text=body,
                          effective_from=date(2025, 9, 15))  # fmt: skip
            s.add(p)
            paras.append(p)
        s.flush()
        obs = []
        for p in paras:
            o = Obligation(paragraph_id=p.id, actor="Payment aggregators", action=p.text,
                           extracted_by="rule", fingerprint=uuid.uuid4().hex)  # fmt: skip
            s.add(o)
            obs.append(o)
        a = Amendment(
            origin="manual", target_document_id=d.id, target_para_no="6(a)",
            action="substitute", effective_from=date(2026, 11, 11), status="pending_review",
            extracted_by="manual", source_ref_text="Amendment circular", fingerprint=tag,
        )  # fmt: skip
        s.add(a)
        s.flush()
        w = World(TestClient(app), str(admin.id), str(other.id), d.id, [o.id for o in obs], a.id)
    yield w
    app.dependency_overrides.clear()
    with session_factory.begin() as s:
        s.execute(delete(Document).where(Document.id == w.doc))
        s.execute(delete(User).where(User.email.like(f"%-{tag}@example.test")))
        s.execute(text("REFRESH MATERIALIZED VIEW chunk_lexemes"))


def test_admins_only(world: World) -> None:
    assert world.client.get("/admin/review/summary").status_code == 401
    assert (
        world.client.get("/admin/review/summary", headers=headers(world.other)).status_code == 403
    )
    res = world.client.get("/admin/review/summary", headers=headers(world.admin))
    assert res.status_code == 200 and res.json()["obligations"] >= 3


def test_obligation_decisions(world: World, session_factory: sessionmaker[Session]) -> None:
    h = headers(world.admin)
    listed = world.client.get(
        "/admin/review/obligations", params={"document_id": world.doc}, headers=h
    ).json()
    assert listed["total"] == 3 and listed["items"][0]["paragraph_text"]

    first, second, third = world.obligations
    edit = {"decision": "approve", "fields": {"action": "Keep net worth of Rs 15 crore",
                                               "applies_to": ["payment_aggregator"]}}  # fmt: skip
    assert world.client.post(f"/admin/review/obligations/{first}", json=edit, headers=h).json() == {
        "status": "approved"
    }
    no_reason = {"decision": "reject", "note": " "}
    assert (
        world.client.post(f"/admin/review/obligations/{second}", json=no_reason, headers=h)
    ).status_code == 422
    bulk = {"ids": [second, third], "decision": "reject", "note": "background, not a duty"}
    assert world.client.post("/admin/review/obligations/bulk", json=bulk, headers=h).json() == {
        "done": 2
    }
    with session_factory() as s:
        o = s.get_one(Obligation, first)
        assert o.action == "Keep net worth of Rs 15 crore" and o.applies_to == [
            "payment_aggregator"
        ]
        assert str(o.reviewed_by_id) == world.admin
        assert s.get_one(Obligation, third).status == "rejected"


def test_amendment_needs_text_then_builds_a_searchable_version(
    world: World, session_factory: sessionmaker[Session]
) -> None:
    h = headers(world.admin)
    url = f"/admin/review/amendments/{world.amendment}"
    items = world.client.get("/admin/review/amendments", headers=h).json()
    item = next(i for i in items if i["id"] == world.amendment)
    assert item["current_text"].startswith("A PA shall have a net worth")

    assert world.client.post(url, json={"decision": "approve"}, headers=h).status_code == 422
    body = {
        "decision": "approve",
        "fields": {"new_text": "A PA shall have a net worth of 25 crore."},
    }
    res = world.client.post(url, json=body, headers=h).json()
    assert res["status"] == "approved" and res["chunks_indexed"] >= 1
    with session_factory() as s:
        versions = s.scalars(
            select(Paragraph).where(Paragraph.document_id == world.doc, Paragraph.para_no == "6(a)")
            .order_by(Paragraph.effective_from)
        ).all()  # fmt: skip
        assert [v.effective_to for v in versions] == [date(2026, 11, 11), None]
        assert s.scalar(select(Chunk.id).where(Chunk.paragraph_id == versions[-1].id))


def test_confirm_document_applicability(
    world: World, session_factory: sessionmaker[Session]
) -> None:
    h = headers(world.admin)
    res = world.client.post(
        f"/admin/review/documents/{world.doc}",
        json={"applies_to": ["payment_aggregator"]},
        headers=h,
    )
    assert res.json() == {
        "id": world.doc,
        "applies_to": ["payment_aggregator"],
        "applies_to_confirmed": True,
    }
    with session_factory() as s:
        assert s.get_one(Document, world.doc).applies_to_confirmed


def test_progress_and_chapter_decisions_need_the_count_seen(world: World) -> None:
    h = headers(world.admin)
    mine = next(
        d for d in world.client.get("/admin/review/progress", headers=h).json()
        if d["document_id"] == world.doc
    )  # fmt: skip
    assert (mine["pending"], mine["approved"], mine["total"]) == (3, 0, 3)
    assert mine["chapters"] == [{"chapter": "", "pending": 3}]
    listed = world.client.get(
        "/admin/review/obligations", params={"document_id": world.doc, "chapter": ""}, headers=h
    ).json()
    assert listed["total"] == 3

    stale = {"document_id": world.doc, "chapter": "", "decision": "approve", "expected": 2}
    res = world.client.post("/admin/review/obligations/chapter", json=stale, headers=h)
    assert res.status_code == 409  # the reviewer saw 2, there are 3: nothing decided
    reject = {**stale, "decision": "reject", "expected": 3}
    assert (
        world.client.post("/admin/review/obligations/chapter", json=reject, headers=h).status_code
        == 422
    )
    ok = {**stale, "expected": 3}
    assert world.client.post("/admin/review/obligations/chapter", json=ok, headers=h).json() == {
        "done": 3
    }
    after = next(
        d for d in world.client.get("/admin/review/progress", headers=h).json()
        if d["document_id"] == world.doc
    )  # fmt: skip
    assert (after["pending"], after["approved"], after["chapters"]) == (0, 3, [])
    assert (
        world.client.get("/admin/review/progress", headers=headers(world.other)).status_code == 403
    )


def test_select_all_decides_every_page_of_the_filter_with_the_count_seen(world: World) -> None:
    h = headers(world.admin)
    listed = world.client.get(
        "/admin/review/obligations", params={"document_id": world.doc, "limit": 1}, headers=h
    ).json()
    assert (listed["total"], len(listed["items"])) == (3, 1)  # one per page, three in all

    stale = {"document_id": world.doc, "decision": "approve", "expected": 2}
    res = world.client.post("/admin/review/obligations/matching", json=stale, headers=h)
    assert res.status_code == 409  # the reviewer saw 2, there are 3: nothing decided
    no_reason = {**stale, "decision": "reject", "expected": 3}
    res = world.client.post("/admin/review/obligations/matching", json=no_reason, headers=h)
    assert res.status_code == 422
    other = world.client.post(
        "/admin/review/obligations/matching", json={**stale, "expected": 3},
        headers=headers(world.other),
    )  # fmt: skip
    assert other.status_code == 403

    ok = {**stale, "expected": 3}
    res = world.client.post("/admin/review/obligations/matching", json=ok, headers=h)
    assert res.json() == {"done": 3}
    after = world.client.get(
        "/admin/review/obligations", params={"document_id": world.doc}, headers=h
    ).json()
    assert after["total"] == 0


def test_an_approval_batch_can_be_sent_back_to_review(world: World) -> None:
    h = headers(world.admin)
    approve = {"document_id": world.doc, "decision": "approve", "expected": 3}
    assert world.client.post(
        "/admin/review/obligations/matching", json=approve, headers=h
    ).json() == {"done": 3}
    batches = [
        b for b in world.client.get("/admin/review/approvals", headers=h).json()
        if b["reviewer_id"] == world.admin
    ]  # fmt: skip
    assert len(batches) == 1 and batches[0]["count"] == 3
    b = batches[0]
    assert b["reviewer"].startswith("admin-")
    body = {"start": b["start"], "end": b["end"], "reviewer_id": b["reviewer_id"], "expected": 2}
    res = world.client.post("/admin/review/approvals/reopen", json=body, headers=h)
    assert res.status_code == 409  # the admin saw 2, the batch has 3: nothing reopened
    res = world.client.post(
        "/admin/review/approvals/reopen", json={**body, "expected": 3}, headers=headers(world.other)
    )
    assert res.status_code == 403
    res = world.client.post(
        "/admin/review/approvals/reopen", json={**body, "expected": 3}, headers=h
    )
    assert res.json() == {"done": 3}
    waiting = world.client.get(
        "/admin/review/obligations", params={"document_id": world.doc}, headers=h
    ).json()
    assert waiting["total"] == 3
