"""Commands for obligations and their review queue.

  reglens-ingest obligations extract DOC [DOC ...] [--llm] [--redo]  queue them for review
  reglens-ingest obligations list [--doc DOC] [--status S] [--limit N]
  reglens-ingest obligations show ID
  reglens-ingest obligations edit ID [--actor A] [--action T] [--deadline D]
                                     [--deadline-date YYYY-MM-DD] [--applies-to a,b]
  reglens-ingest obligations approve ID [ID ...] [--note N]
  reglens-ingest obligations reject ID --note N
  reglens-ingest obligations triage [--apply --reviewer EMAIL] [--report PATH] [--recheck]
                                     rule check of the whole queue (dry run by default);
                                     --recheck: correct earlier rule-check decisions that
                                     the current rules decide differently

Only approved obligations reach organisations' trackers.
"""

import argparse
from datetime import date

from sqlalchemy.orm import Session, sessionmaker

from reglens_core.db.models import Obligation, Paragraph
from reglens_core.obligations import ObligationReviewError, approve, edit, pending, reject


def add_commands(sub: argparse._SubParsersAction) -> None:  # type: ignore[type-arg]
    ob = sub.add_parser("obligations", help="extract and review obligations")
    ob_sub = ob.add_subparsers(dest="ob_cmd", required=True)
    ex = ob_sub.add_parser("extract", help="queue obligations from documents for review")
    ex.add_argument("docs", type=int, nargs="+")
    ex.add_argument("--llm", action="store_true", help="shorten actions with a free LLM")
    ex.add_argument("--redo", action="store_true", help="replace pending (unreviewed) ones")
    ex.add_argument("--any-doc", action="store_true", help="also read amending circulars")
    ls = ob_sub.add_parser("list")
    ls.add_argument("--doc", type=int)
    ls.add_argument("--status", default="pending_review")
    ls.add_argument("--limit", type=int)
    ob_sub.add_parser("show").add_argument("id", type=int)
    ed = ob_sub.add_parser("edit")
    ed.add_argument("id", type=int)
    ed.add_argument("--actor")
    ed.add_argument("--action")
    ed.add_argument("--deadline", dest="deadline_text")
    ed.add_argument("--deadline-date", type=date.fromisoformat)
    ed.add_argument("--applies-to", help="comma list, or '' for every regulated entity")
    ap = ob_sub.add_parser("approve")
    ap.add_argument("ids", type=int, nargs="+")
    ap.add_argument("--note")
    rj = ob_sub.add_parser("reject")
    rj.add_argument("id", type=int)
    rj.add_argument("--note", required=True)
    tr = ob_sub.add_parser("triage", help="rule check of the whole queue (dry run by default)")
    tr.add_argument("--apply", action="store_true", help="approve and reject as planned")
    tr.add_argument("--reviewer", help="email of the admin the decisions are recorded under")
    tr.add_argument("--report", default="data/triage/report.md")
    tr.add_argument(
        "--recheck", action="store_true", help="correct earlier rule-check decisions instead"
    )


def _line(o: Obligation, para_no: str) -> str:
    applies = ",".join(o.applies_to) or "all"
    deadline = f"  by: {o.deadline_text}" if o.deadline_text else ""
    return (
        f"[{o.id}] {o.status:<14} {o.extracted_by:<4} para {para_no:<12} {o.actor[:24]:<24} "
        f"({applies}) {o.action[:90]}{deadline}"
    )


def run(args: argparse.Namespace, factory: sessionmaker[Session]) -> int:
    try:
        if args.ob_cmd == "extract":
            from reglens_ingest.obligations import extract

            provider = None
            if args.llm:
                from reglens_core.answering import make_provider

                provider = make_provider()
                if provider is None:
                    print("No LLM configured; using the rule wording only.")
            st = extract(
                factory, args.docs, provider, redo=args.redo, consolidated_only=not args.any_doc
            )
            print(
                f"{st.paragraphs} paragraphs read, {st.queued} obligations queued "
                f"({st.by_llm} shortened by the LLM), {st.already_done} already had one"
            )
            for reason, n in st.skipped.items():
                print(f"   skipped {n}: {reason}")
            for p in st.problems[:20]:
                print(f"   ! {p}")
            print("Review with `reglens-ingest obligations list`.")
        elif args.ob_cmd == "list":
            rows = pending(factory, args.doc, args.status, args.limit)
            with factory() as s:
                paras = {o.id: s.get_one(Paragraph, o.paragraph_id).para_no for o in rows}
            for o in rows:
                print(_line(o, paras[o.id]))
            print(f"{len(rows)} {args.status}")
        elif args.ob_cmd == "show":
            with factory() as s:
                o = s.get(Obligation, args.id)
                if o is None:
                    raise ObligationReviewError(f"no obligation {args.id}")
                p = s.get_one(Paragraph, o.paragraph_id)
                print(_line(o, p.para_no))
                print(f"  action: {o.action}")
                print(f"  paragraph {p.para_no} (document {p.document_id}): {p.text[:1500]}")
                if o.review_note:
                    print(f"  note: {o.review_note}")
        elif args.ob_cmd == "edit":
            fields: dict[str, object] = {
                k: getattr(args, k)
                for k in ("actor", "action", "deadline_text", "deadline_date")
                if getattr(args, k) is not None
            }
            if args.applies_to is not None:
                fields["applies_to"] = [a.strip() for a in args.applies_to.split(",") if a.strip()]
            edit(factory, args.id, **fields)
            print(f"[{args.id}] updated: {', '.join(fields)}")
        elif args.ob_cmd == "approve":
            for i in args.ids:
                approve(factory, i, args.note)
            print(f"{len(args.ids)} approved")
        elif args.ob_cmd == "reject":
            reject(factory, args.id, args.note)
            print(f"[{args.id}] rejected")
        elif args.ob_cmd == "triage":
            return _triage(args, factory)
    except ObligationReviewError as exc:
        print(f"Not done: {exc}")
        return 1
    return 0


def _triage(args: argparse.Namespace, factory: sessionmaker[Session]) -> int:
    from collections import Counter
    from pathlib import Path

    from sqlalchemy import func, select

    from reglens_core import triage
    from reglens_core.db.models import User

    decisions = triage.plan(factory, recheck=args.recheck)
    counts = Counter(str(d["decision"]) for d in decisions)
    report = Path(args.report)
    report.parent.mkdir(parents=True, exist_ok=True)
    what = "earlier rule-check decisions to change" if args.recheck else "waiting obligations"
    lines = [f"# Rule check of {len(decisions)} {what}", ""]
    lines += [f"- {k}: {counts.get(k, 0)}" for k in ("approve", "reject", "leave")]
    for kind in ("reject", "leave", "approve"):
        lines += ["", f"## {kind} ({counts.get(kind, 0)})", ""]
        for d in decisions:
            if d["decision"] == kind:
                text = " ".join(str(d["action"]).split())[:300]
                lines.append(f"- [{d['id']}] {d['document']} para {d['para_no']}: {text}")
                was = f" (was {d['status']})" if args.recheck else ""
                lines.append(f"  _{d['reason']}_{was}")
    report.write_text("\n".join(lines) + "\n", encoding="utf-8")
    print(
        f"{len(decisions)} {what}: {counts.get('approve', 0)} approve, "
        f"{counts.get('reject', 0)} reject, {counts.get('leave', 0)} left for a person"
    )
    print(f"Every decision and its reason: {report}")
    if not args.apply:
        print("Dry run: nothing changed. Add --apply --reviewer EMAIL to decide.")
        return 0
    if not args.reviewer:
        print("Not done: --apply needs --reviewer EMAIL (an admin's account).")
        return 1
    with factory() as s:
        reviewer = s.scalar(select(User.id).where(func.lower(User.email) == args.reviewer.lower()))
    if reviewer is None:
        print(f"Not done: no account for {args.reviewer}. Sign in to RegLens once first.")
        return 1
    done = triage.apply(factory, decisions, reviewer)
    print(
        f"Approved {done['approve']}, rejected {done['reject']}, "
        f"{'sent back' if args.recheck else 'left'} {done['leave']} for a person"
        f" ({done['skipped']} already decided elsewhere)."
    )
    print("Undo a batch from /admin/review > Recent approvals.")
    return 0
