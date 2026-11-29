"""Row-level security: an organisation only ever sees and writes its own rows."""

import uuid
from uuid import UUID

import pytest
from sqlalchemy import func, select, text
from sqlalchemy.exc import DBAPIError, IntegrityError
from sqlalchemy.orm import Session, sessionmaker

from reglens_core.db import APP_ROLE, org_session
from reglens_core.db.models import Answer, Document, Organisation, Question


def _make_org(factory: sessionmaker[Session]) -> UUID:
    with factory.begin() as s:  # owner role: setting up orgs is an admin action
        org = Organisation(name="Test org", slug=f"org-{uuid.uuid4().hex[:8]}")
        s.add(org)
        s.flush()
        return org.id


@pytest.fixture
def two_orgs(session_factory: sessionmaker[Session]) -> tuple[UUID, UUID]:
    a, b = _make_org(session_factory), _make_org(session_factory)
    for org in (a, b):
        with org_session(session_factory, org) as s:
            s.add(Question(org_id=org, query=f"question from {org}"))
    return a, b


def test_org_sees_only_its_own_questions(
    session_factory: sessionmaker[Session], two_orgs: tuple[UUID, UUID]
) -> None:
    a, _ = two_orgs
    with org_session(session_factory, a) as s:
        orgs = set(s.scalars(select(Question.org_id)).all())
    assert orgs == {a}


def test_no_org_set_means_no_rows(
    session_factory: sessionmaker[Session], two_orgs: tuple[UUID, UUID]
) -> None:
    with session_factory.begin() as s:
        s.execute(text(f"SET LOCAL ROLE {APP_ROLE}"))
        assert s.scalar(select(func.count()).select_from(Question)) == 0


def test_cannot_write_rows_for_another_org(
    session_factory: sessionmaker[Session], two_orgs: tuple[UUID, UUID]
) -> None:
    a, b = two_orgs
    with (
        pytest.raises(DBAPIError, match="row-level security"),
        org_session(session_factory, a) as s,
    ):
        s.add(Question(org_id=b, query="sneaky"))
        s.flush()


def test_cannot_attach_answer_to_another_orgs_question(
    session_factory: sessionmaker[Session], two_orgs: tuple[UUID, UUID]
) -> None:
    a, b = two_orgs
    with session_factory.begin() as s:
        b_question = s.scalars(select(Question.id).where(Question.org_id == b)).first()

    with (
        pytest.raises(IntegrityError, match="fk_answers_question_id_questions"),
        org_session(session_factory, a) as s,
    ):
        s.add(Answer(question_id=b_question, org_id=a, abstained=False))
        s.flush()


def test_app_role_cannot_modify_shared_regulations(
    session_factory: sessionmaker[Session], two_orgs: tuple[UUID, UUID]
) -> None:
    a, _ = two_orgs
    with pytest.raises(DBAPIError, match="permission denied"), org_session(session_factory, a) as s:
        s.add(Document(title="x", doc_type="other", url="https://example.org/x"))
        s.flush()
