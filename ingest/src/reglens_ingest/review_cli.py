"""Commands for amendment links and the review queue.

  reglens-ingest amendments footnotes DOC      links from a consolidated direction's footnotes
  reglens-ingest amendments backfill DOC       import the circulars those footnotes name
  reglens-ingest amendments extract DOC [--llm]  read an amending circular's own text
  reglens-ingest review list [--doc DOC] [--status pending_review|approved|rejected]
  reglens-ingest review show ID
  reglens-ingest review edit ID [--new-text T] [--para P] [--target-doc D]
                                [--effective-from YYYY-MM-DD] [--action A]
  reglens-ingest review approve ID [ID ...] [--note N]
  reglens-ingest review approve-footnotes DOC  approve every pending footnote link of a document
  reglens-ingest review reject ID --note N

Approving can create paragraph versions; run `reglens-ingest embed` afterwards.
"""

import argparse
from datetime import date
from pathlib import Path

from sqlalchemy.orm import Session, sessionmaker

from reglens_core.amendments import ReviewError, approve, edit, pending, reject
from reglens_core.db.models import Amendment
from reglens_core.db.vocab import AmendmentOrigin


def add_commands(sub: argparse._SubParsersAction) -> None:  # type: ignore[type-arg]
    am = sub.add_parser("amendments", help="find amendment links (they go to review)")
    am_sub = am.add_subparsers(dest="am_cmd", required=True)
    for name, help_ in (
        ("footnotes", "links from a consolidated direction's footnotes"),
        ("backfill", "import the circulars named in footnotes"),
        ("extract", "read an amending circular's text"),
    ):
        p = am_sub.add_parser(name, help=help_)
        p.add_argument("doc", type=int)
        if name == "extract":
            p.add_argument("--llm", action="store_true", help="LLM fallback for unparsed text")

    rv = sub.add_parser("review", help="the amendment review queue")
    rv_sub = rv.add_subparsers(dest="rv_cmd", required=True)
    lst = rv_sub.add_parser("list")
    lst.add_argument("--doc", type=int)
    lst.add_argument("--status", default="pending_review")
    rv_sub.add_parser("show").add_argument("id", type=int)
    ed = rv_sub.add_parser("edit")
    ed.add_argument("id", type=int)
    ed.add_argument("--new-text")
    ed.add_argument("--para", dest="target_para_no")
    ed.add_argument("--target-doc", dest="target_document_id", type=int)
    ed.add_argument("--effective-from", type=date.fromisoformat)
    ed.add_argument("--action", choices=["amend", "substitute", "insert", "delete"])
    ap = rv_sub.add_parser("approve")
    ap.add_argument("ids", type=int, nargs="+")
    ap.add_argument("--note")
    rv_sub.add_parser("approve-footnotes").add_argument("doc", type=int)
    rj = rv_sub.add_parser("reject")
    rj.add_argument("id", type=int)
    rj.add_argument("--note", required=True)


def _line(a: Amendment) -> str:
    src = a.source_ref_text or a.source_url or f"document {a.source_document_id}"
    return (
        f"[{a.id}] {a.status:<14} {a.origin:<8} {a.action:<10} {a.target_para_no or '?':<14} "
        f"from {a.effective_from or '?'}  conf={a.confidence or 0:.2f}  via {src[:60]}"
    )


def run(args: argparse.Namespace, factory: sessionmaker[Session], data_dir: Path) -> int:
    from reglens_ingest.amendments.pipeline import backfill_sources, circular_links, footnote_links

    if args.cmd == "amendments":
        if args.am_cmd == "footnotes":
            st = footnote_links(factory, args.doc)
            print(
                f"{st.found} footnote links, {st.new} new in the queue, "
                f"{st.already_queued} already queued, {len(st.unparsed)} unparsed"
            )
            for u in st.unparsed[:20]:
                print(f"   ? {u}")
            return 0
        if args.am_cmd == "backfill":
            from reglens_ingest.cli import _client

            with _client() as client:
                imported, linked = backfill_sources(factory, client, data_dir, args.doc)
            print(f"{imported} circulars imported, {linked} links now point at them")
            return 0
        if args.am_cmd == "extract":
            from reglens_core.answering import make_provider
            from reglens_ingest.cli import _client

            provider = make_provider() if args.llm else None
            with _client() as client:
                st = circular_links(factory, args.doc, client, provider)
            print(
                f"{st.found} links found, {st.new} new in the queue, "
                f"{st.already_queued} already queued"
            )
            for p in st.problems:
                print(f"   ! {p}")
            return 0

    if args.cmd == "review":
        try:
            if args.rv_cmd == "list":
                rows = pending(factory, args.doc, args.status)
                for a in rows:
                    print(_line(a))
                print(f"{len(rows)} {args.status}")
            elif args.rv_cmd == "show":
                with factory() as s:
                    a = s.get_one(Amendment, args.id)
                    print(_line(a))
                    for label, value in (
                        ("target", a.target_ref_text),
                        ("evidence", a.evidence_text),
                        ("new text", a.new_text),
                        ("old text", a.old_text),
                        ("note", a.review_note),
                    ):
                        if value:
                            print(f"  {label}: {value[:1500]}")
            elif args.rv_cmd == "edit":
                fields = {
                    k: getattr(args, k)
                    for k in (
                        "new_text",
                        "target_para_no",
                        "target_document_id",
                        "effective_from",
                        "action",
                    )
                    if getattr(args, k) is not None
                }
                edit(factory, args.id, **fields)
                print(f"[{args.id}] updated: {', '.join(fields)}")
            elif args.rv_cmd == "approve":
                for i in args.ids:
                    r = approve(factory, i, note=args.note)
                    print(f"[{i}] approved: {r.outcome}")
                print("Run `reglens-ingest embed` so new versions become searchable.")
            elif args.rv_cmd == "approve-footnotes":
                rows = [
                    a
                    for a in pending(factory, args.doc)
                    if a.origin == AmendmentOrigin.FOOTNOTE.value
                    and a.target_document_id == args.doc
                ]
                outcomes: dict[str, int] = {}
                for a in rows:
                    r = approve(factory, a.id, note="footnote approved in bulk by reviewer")
                    key = r.outcome.split(" (")[0]
                    outcomes[key] = outcomes.get(key, 0) + 1
                print(f"{len(rows)} footnote links approved: {outcomes}")
                print("Run `reglens-ingest embed` so new versions become searchable.")
            elif args.rv_cmd == "reject":
                reject(factory, args.id, args.note)
                print(f"[{args.id}] rejected")
        except ReviewError as exc:
            print(f"Not done: {exc}")
            return 1
        return 0
    return 2
