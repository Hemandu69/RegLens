"""reglens-ingest command line.

reglens-ingest import-feeds [--no-pdf]   daily job: RSS -> documents
reglens-ingest add-url URL [URL ...]     import specific detail pages (MVP backfill)
reglens-ingest apply-corrections        repeals and metadata in corrections.py
reglens-ingest encrypt-at-rest          seal plain-text notes and messages (DATA_ENCRYPTION_KEY)
reglens-ingest needs-files [--all]       PDFs to download by hand into data/raw/inbox/
reglens-ingest import-inbox              attach hand-downloaded PDFs
reglens-ingest parse [ID ...] [--force]  split documents into numbered paragraphs
reglens-ingest parse-report ID [--out F] dump paragraphs as Markdown for hand-checking
reglens-ingest embed                     chunk parsed paragraphs and embed them (local model)
reglens-ingest amendments ... / review ... amendment links and the review queue (review_cli.py)
reglens-ingest obligations ...             obligations and their review queue (obligations_cli.py)
reglens-ingest digest ...                  the weekly change digest (digest_cli.py)
"""

import argparse
import json
import logging
import sys
from dataclasses import asdict

from sqlalchemy.orm import sessionmaker

from reglens_core.config import settings
from reglens_core.db import make_engine
from reglens_ingest import digest_cli, obligations_cli, review_cli
from reglens_ingest.corrections import correct_and_track
from reglens_ingest.http import PoliteClient
from reglens_ingest.importer import import_feeds, import_urls
from reglens_ingest.inbox import documents_needing_files, import_inbox
from reglens_ingest.parse.store import ParseRefused, documents_to_parse, parse_document
from reglens_ingest.report import paragraphs_markdown


def _client() -> PoliteClient:
    return PoliteClient(
        user_agent=settings.scraper_user_agent,
        delay_seconds=settings.scraper_delay_seconds,
        cache_dir=settings.data_dir / "cache" / "http",
    )


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="reglens-ingest")
    sub = parser.add_subparsers(dest="cmd", required=True)
    feeds = sub.add_parser("import-feeds", help="import new items from the RBI RSS feed")
    feeds.add_argument("--no-pdf", action="store_true", help="skip PDF downloads")
    add = sub.add_parser("add-url", help="import specific RBI detail pages")
    add.add_argument("urls", nargs="+")
    add.add_argument("--no-pdf", action="store_true")
    sub.add_parser("encrypt-at-rest", help="encrypt plain-text notes and contact messages")
    sub.add_parser("apply-corrections", help="apply corrections.py (repeals, dates, scope)")
    needs = sub.add_parser("needs-files", help="list documents waiting for a manual PDF")
    needs.add_argument("--all", action="store_true", help="include non-MVP topics")
    sub.add_parser("import-inbox", help="attach PDFs saved in data/raw/inbox/")
    parse = sub.add_parser("parse", help="split documents into numbered paragraphs")
    parse.add_argument("ids", nargs="*", type=int, help="default: MVP docs not yet parsed")
    parse.add_argument("--force", action="store_true", help="re-parse despite reviewed work")
    embed = sub.add_parser("embed", help="chunk parsed paragraphs and embed them")
    embed.add_argument("--rebuild", action="store_true", help="drop and rebuild all chunks")
    review_cli.add_commands(sub)
    obligations_cli.add_commands(sub)
    digest_cli.add_commands(sub)
    report = sub.add_parser("parse-report", help="Markdown dump for the parsing check")
    report.add_argument("id", type=int)
    report.add_argument("--out", help="write to this file instead of stdout")
    args = parser.parse_args(argv)

    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(name)s: %(message)s")
    for noisy in ("httpx", "httpx2", "huggingface_hub", "sentence_transformers"):
        logging.getLogger(noisy).setLevel(logging.WARNING)
    engine = make_engine()
    factory = sessionmaker(bind=engine)
    data_dir = settings.data_dir

    try:
        if args.cmd in ("import-feeds", "add-url"):
            with _client() as client:
                if args.cmd == "import-feeds":
                    stats = import_feeds(factory, client, data_dir, download_pdfs=not args.no_pdf)
                else:
                    stats = import_urls(
                        factory, client, data_dir, args.urls, download_pdfs=not args.no_pdf
                    )
                print(json.dumps({**asdict(stats), "robots": client.robots_status}, indent=2))
                if stats.pdf_needs_manual:
                    print("\nSome PDFs need a manual download: run `reglens-ingest needs-files`.")
            return 1 if stats.failed and not stats.new else 0

        if args.cmd == "encrypt-at-rest":
            from reglens_core import crypto

            if not crypto.enabled():
                print("DATA_ENCRYPTION_KEY isn't set here: nothing encrypted.")
                return 0
            print(json.dumps(crypto.encrypt_existing(factory), indent=2))
            return 0

        if args.cmd == "apply-corrections":
            with _client() as client:
                print(json.dumps(correct_and_track(factory, client, data_dir), indent=2))
            return 0

        if args.cmd == "needs-files":
            docs = documents_needing_files(factory, mvp_only=not args.all)
            for d in docs:
                print(f"[{d.id}] {d.issued_on}  {d.title}\n      PDF:  {d.file_url}\n")
            print(f"{len(docs)} document(s). Save the PDFs into {data_dir / 'raw' / 'inbox'}")
            print("then run `reglens-ingest import-inbox`.")
            return 0

        if args.cmd == "import-inbox":
            print(json.dumps(asdict(import_inbox(factory, data_dir)), indent=2))
            return 0

        if args.cmd == "parse":
            ids = args.ids or documents_to_parse(factory)
            failures = 0
            with _client() as client:
                for doc_id in ids:
                    try:
                        r = parse_document(factory, doc_id, client, data_dir, force=args.force)
                    except (FileNotFoundError, ParseRefused) as exc:
                        failures += 1
                        print(f"[{doc_id}] skipped: {exc}")
                        continue
                    print(
                        f"[{doc_id}] {r.source}: {r.paragraphs} paragraphs, {r.tables} tables, "
                        f"{r.with_footnotes} with footnotes, {len(r.warnings)} warnings"
                    )
                    for w in r.warnings[:10]:
                        print(f"      ! {w}")
            print(f"{len(ids) - failures}/{len(ids)} parsed")
            return 1 if failures and failures == len(ids) else 0

        if args.cmd == "embed":
            from reglens_core.retrieval import default_embedder  # loads torch: import lazily
            from reglens_ingest.embed import embed_pending

            stats = embed_pending(factory, default_embedder(), rebuild=args.rebuild)
            print(json.dumps(asdict(stats), indent=2))
            return 0

        if args.cmd in ("amendments", "review"):
            return review_cli.run(args, factory, data_dir)
        if args.cmd == "obligations":
            return obligations_cli.run(args, factory)
        if args.cmd == "digest":
            return digest_cli.run(args, factory)

        if args.cmd == "parse-report":
            md = paragraphs_markdown(factory, args.id)
            if args.out:
                with open(args.out, "w", encoding="utf-8") as f:
                    f.write(md)
                print(f"wrote {args.out}")
            else:
                sys.stdout.reconfigure(encoding="utf-8")  # type: ignore[attr-defined]
                print(md)
            return 0
    finally:
        engine.dispose()
    return 2


if __name__ == "__main__":
    sys.exit(main())
