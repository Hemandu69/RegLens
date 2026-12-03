"""The background worker: one process, two schedules (India time).

  daily  07:00  import new RBI items -> parse MVP documents -> queue amendment links ->
                embed new paragraphs -> queue obligations. Anything extracted waits for review.
  weekly Mon 08:00  email the digest for the week that just ended.

  reglens-worker                 run the schedule (Docker service `worker`)
  reglens-worker --once daily    run one job now and exit (also usable from cron or CI)
  reglens-worker --once weekly

Two workers can't run the same job at once: each job holds a Postgres advisory lock.
Every run, including failures, is recorded in the jobs table for the admin dashboard.
The LLM is not used by default (free quotas are kept for answering); set WORKER_USE_LLM=true
to shorten obligations and read amending circulars with it.
"""

import argparse
import contextlib
import logging
import os
import traceback
from collections.abc import Callable
from datetime import UTC, datetime
from typing import Any

from sqlalchemy import text
from sqlalchemy.orm import Session, sessionmaker

from reglens_core.config import settings
from reglens_core.db import make_engine
from reglens_core.db.models import Document, Job
from reglens_core.db.vocab import DocumentType, JobStatus

log = logging.getLogger("reglens.worker")
LOCKS = {"daily": 7_001, "weekly": 7_002}


def _provider():  # type: ignore[no-untyped-def]
    if os.environ.get("WORKER_USE_LLM", "").lower() not in ("1", "true", "yes"):
        return None
    from reglens_core.answering import make_provider

    return make_provider()


def _change_alerts(factory: sessionmaker[Session]) -> dict[str, int]:
    """Email followers about approved changes the API didn't get to (catch-up)."""
    from reglens_core.mailer import MailError, Message, make_mailer
    from reglens_core.watch import send_change_alerts

    mailer = make_mailer()

    def send(m: Message) -> bool:
        try:
            mailer.send(m)
            return True
        except MailError as exc:
            log.warning("change alert not sent: %s", exc)
            return False

    return send_change_alerts(factory, send, settings.site_url.rstrip("/"))


def daily(factory: sessionmaker[Session]) -> dict[str, Any]:
    from reglens_core.retrieval import default_embedder
    from reglens_ingest.amendments.pipeline import circular_links, footnote_links
    from reglens_ingest.cli import _client
    from reglens_ingest.corrections import correct_and_track, due_reparses
    from reglens_ingest.embed import embed_pending
    from reglens_ingest.importer import import_feeds
    from reglens_ingest.obligations import extract
    from reglens_ingest.parse.store import ParseRefused, documents_to_parse, parse_document

    provider = _provider()
    out: dict[str, Any] = {"parsed": [], "parse_failed": 0, "amendment_links": 0}
    with _client() as client:
        stats = import_feeds(factory, client, settings.data_dir, download_pdfs=True)
        out["imported"] = stats.new
        out["corrections"] = correct_and_track(factory, client, settings.data_dir)
        redo = due_reparses(factory)  # corrections.py: parser fixes for unreviewed documents
        todo = documents_to_parse(factory)
        for doc_id in todo + [d for d in redo if d not in todo]:
            try:
                parse_document(factory, doc_id, client, settings.data_dir, force=doc_id in redo)
                out["parsed"].append(doc_id)
            except (FileNotFoundError, ParseRefused) as exc:
                out["parse_failed"] += 1
                log.info("document %s not parsed: %s", doc_id, exc)
        for doc_id in out["parsed"]:
            with factory() as s:
                doc_type = s.get_one(Document, doc_id).doc_type
            if doc_type in (
                DocumentType.MASTER_DIRECTION.value,
                DocumentType.MASTER_CIRCULAR.value,
            ):
                out["amendment_links"] += footnote_links(factory, doc_id).new
            else:
                out["amendment_links"] += circular_links(factory, doc_id, client, provider).new
    out["change_alerts"] = _change_alerts(factory)
    # Always: also rebuilds chunks made under an older chunk format (quick when none are).
    out["embedded"] = embed_pending(factory, default_embedder()).chunks_embedded
    if out["parsed"]:
        out["obligations_queued"] = extract(factory, out["parsed"], provider).queued
    return out


def weekly(factory: sessionmaker[Session]) -> dict[str, Any]:
    from dataclasses import asdict

    from reglens_core.digest_job import send_weekly
    from reglens_core.mailer import make_mailer

    r = send_weekly(factory, make_mailer())
    return {k: v for k, v in asdict(r).items() if k != "errors"}


JOBS: dict[str, Callable[[sessionmaker[Session]], dict[str, Any]]] = {
    "daily": daily,
    "weekly": weekly,
}


def run_job(factory: sessionmaker[Session], name: str) -> bool:
    """Run one job under its advisory lock and record the outcome. False if it failed."""
    engine = factory.kw["bind"]
    with engine.connect() as lock_conn:
        got = lock_conn.execute(text("SELECT pg_try_advisory_lock(:k)"), {"k": LOCKS[name]})
        if not got.scalar():
            log.warning("%s job is already running elsewhere; skipped", name)
            return True
        started = datetime.now(UTC)
        status, result, error = JobStatus.SUCCEEDED, None, None
        try:
            result = JOBS[name](factory)
            log.info("%s job done: %s", name, result)
        except Exception as exc:  # noqa: BLE001 - the worker must keep running
            status, error = JobStatus.FAILED, f"{exc.__class__.__name__}: {exc}"[:2000]
            log.error("%s job failed\n%s", name, traceback.format_exc())
        finally:
            # If the connection dropped during a long job, the lock went with it: the run's
            # outcome must still be recorded below.
            try:
                lock_conn.execute(text("SELECT pg_advisory_unlock(:k)"), {"k": LOCKS[name]})
            except Exception as exc:  # noqa: BLE001
                log.warning("%s lock connection lost (%s); the lock was released with it",
                            name, exc.__class__.__name__)  # fmt: skip
    with factory.begin() as s:
        s.add(
            Job(
                job_type=f"worker_{name}",
                status=status.value,
                result=result,
                error=error,
                started_at=started,
                finished_at=datetime.now(UTC),
                attempts=1,
            )
        )
    return status == JobStatus.SUCCEEDED


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="reglens-worker")
    parser.add_argument("--once", choices=sorted(JOBS), help="run one job now and exit")
    args = parser.parse_args(argv)
    logging.basicConfig(
        level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s"
    )
    for noisy in ("httpx", "huggingface_hub", "sentence_transformers", "apscheduler"):
        logging.getLogger(noisy).setLevel(logging.WARNING)
    factory = sessionmaker(bind=make_engine())

    if args.once:
        return 0 if run_job(factory, args.once) else 1

    from apscheduler.schedulers.blocking import BlockingScheduler
    from apscheduler.triggers.cron import CronTrigger

    sched = BlockingScheduler(timezone="Asia/Kolkata")
    sched.add_job(run_job, CronTrigger(hour=7, minute=0), args=[factory, "daily"],
                  id="daily", misfire_grace_time=3 * 3600, coalesce=True)  # fmt: skip
    sched.add_job(run_job, CronTrigger(day_of_week="mon", hour=8, minute=0),
                  args=[factory, "weekly"], id="weekly", misfire_grace_time=12 * 3600,
                  coalesce=True)  # fmt: skip
    log.info("worker started: daily import 07:00 IST, digest Mondays 08:00 IST")
    with contextlib.suppress(KeyboardInterrupt, SystemExit):
        sched.start()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
