"""Shared pytest fixtures (loaded by the repo-root conftest.py).

Database fixtures: each test session migrates a throwaway database and drops it afterwards.

Needs Postgres with pgvector (infra/docker-compose.yml). Tests are skipped if it isn't
reachable, unless REGLENS_REQUIRE_DB=1 (set in CI), where that is a failure.
"""

import os
import uuid
from collections.abc import Callable, Iterator
from pathlib import Path

import pytest
from alembic import command
from alembic.config import Config
from sqlalchemy import Engine, create_engine, text
from sqlalchemy.engine import make_url
from sqlalchemy.orm import Session, sessionmaker

REPO_ROOT = Path(__file__).resolve().parents[3]
ADMIN_URL = os.environ.get(
    "TEST_DATABASE_ADMIN_URL", "postgresql+psycopg://reglens:reglens@127.0.0.1:5432/postgres"
)


def alembic_config(url: str) -> Config:
    cfg = Config(str(REPO_ROOT / "alembic.ini"))
    cfg.set_main_option("sqlalchemy.url", url)
    return cfg


@pytest.fixture(scope="session")
def admin_engine() -> Iterator[Engine]:
    engine = create_engine(ADMIN_URL, isolation_level="AUTOCOMMIT")
    try:
        with engine.connect():
            pass
    except Exception as exc:  # noqa: BLE001
        if os.environ.get("REGLENS_REQUIRE_DB") == "1":
            raise
        pytest.skip(f"Postgres not reachable at {ADMIN_URL}: {exc.__class__.__name__}")
    yield engine
    engine.dispose()


@pytest.fixture(scope="session")
def make_db(admin_engine: Engine) -> Iterator[Callable[[], str]]:
    """Factory: create an empty database and return its URL. All are dropped at the end."""
    created: list[str] = []

    def _make() -> str:
        name = f"reglens_test_{uuid.uuid4().hex[:8]}"
        with admin_engine.connect() as conn:
            conn.execute(text(f'CREATE DATABASE "{name}"'))
        created.append(name)
        return make_url(ADMIN_URL).set(database=name).render_as_string(hide_password=False)

    yield _make

    with admin_engine.connect() as conn:
        for name in created:
            conn.execute(text(f'DROP DATABASE IF EXISTS "{name}" WITH (FORCE)'))


@pytest.fixture(scope="session")
def db_url(make_db: Callable[[], str]) -> str:
    url = make_db()
    command.upgrade(alembic_config(url), "head")
    return url


@pytest.fixture(scope="session")
def engine(db_url: str) -> Iterator[Engine]:
    eng = create_engine(db_url)
    yield eng
    eng.dispose()


@pytest.fixture(scope="session")
def session_factory(engine: Engine) -> sessionmaker[Session]:
    return sessionmaker(bind=engine)


@pytest.fixture(autouse=True)
def _mail_in_memory(monkeypatch: pytest.MonkeyPatch) -> Iterator[list]:  # type: ignore[type-arg]
    """No test sends real email or writes to data/outbox: mail goes to MemoryMailer.sent."""
    from reglens_core.config import settings
    from reglens_core.mailer import MemoryMailer

    monkeypatch.setattr(settings, "email_backend", "memory")
    MemoryMailer.sent.clear()
    yield MemoryMailer.sent
    MemoryMailer.sent.clear()
