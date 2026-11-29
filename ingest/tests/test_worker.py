"""The worker records every run and never runs the same job twice at once."""

import pytest
from sqlalchemy import select, text
from sqlalchemy.orm import Session, sessionmaker

from reglens_core.db.models import Job
from reglens_ingest import worker


def _last(factory: sessionmaker[Session], name: str) -> Job:
    with factory() as s:
        return s.scalars(
            select(Job).where(Job.job_type == f"worker_{name}").order_by(Job.id.desc())
        ).first()  # type: ignore[return-value]


def test_success_and_failure_are_recorded(
    session_factory: sessionmaker[Session], monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setitem(worker.JOBS, "daily", lambda f: {"imported": 3})
    assert worker.run_job(session_factory, "daily")
    ok = _last(session_factory, "daily")
    assert ok.status == "succeeded" and ok.result == {"imported": 3}

    def boom(f: sessionmaker[Session]) -> dict[str, object]:
        raise RuntimeError("rbi.org.in timed out")

    monkeypatch.setitem(worker.JOBS, "daily", boom)
    assert not worker.run_job(session_factory, "daily")
    failed = _last(session_factory, "daily")
    assert failed.status == "failed" and "timed out" in (failed.error or "")


def test_a_job_already_running_elsewhere_is_skipped(
    session_factory: sessionmaker[Session], monkeypatch: pytest.MonkeyPatch
) -> None:
    calls: list[int] = []
    monkeypatch.setitem(worker.JOBS, "weekly", lambda f: calls.append(1) or {})
    engine = session_factory.kw["bind"]
    with engine.connect() as other:
        other.execute(text("SELECT pg_advisory_lock(:k)"), {"k": worker.LOCKS["weekly"]})
        try:
            assert worker.run_job(session_factory, "weekly")
        finally:
            other.execute(text("SELECT pg_advisory_unlock(:k)"), {"k": worker.LOCKS["weekly"]})
    assert calls == []
