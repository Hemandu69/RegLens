"""Engine and session helpers.

Row-level security: org data (org_obligations, questions, answers, feedback) is only visible
to the `reglens_app` role, filtered by the `app.current_org_id` setting. `org_session` sets
both for one transaction (SET LOCAL), so nothing leaks between pooled connections. If no org
is set, the policies match no rows (fail closed).

The connecting (owner) role bypasses RLS. Use it only for ingestion and admin jobs, never to
serve an organisation's request.
"""

from collections.abc import Iterator
from contextlib import contextmanager
from uuid import UUID

from sqlalchemy import Engine, create_engine, text
from sqlalchemy.orm import Session, sessionmaker

from reglens_core.config import settings

APP_ROLE = "reglens_app"


def make_engine(url: str | None = None) -> Engine:
    # connect_timeout: fail in seconds, not hang, when the database is down. Keepalives stop
    # a hosted database's proxy dropping a connection that waits idle through a long job
    # (the worker's advisory-lock connection).
    return create_engine(
        url or settings.database_url,
        pool_pre_ping=True,
        connect_args={
            "connect_timeout": 10,
            "keepalives": 1,
            "keepalives_idle": 60,
            "keepalives_interval": 15,
            "keepalives_count": 4,
        },
    )


@contextmanager
def org_session(factory: sessionmaker[Session], org_id: UUID) -> Iterator[Session]:
    """A transaction scoped to one organisation, with RLS enforced. Commits on success."""
    with factory.begin() as session:
        session.execute(text(f"SET LOCAL ROLE {APP_ROLE}"))
        session.execute(
            text("SELECT set_config('app.current_org_id', :org, true)"), {"org": str(org_id)}
        )
        yield session
