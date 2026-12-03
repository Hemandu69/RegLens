"""Rule-based first pass over the obligation review queue.

Each extracted obligation is one of:

- approve: it states a duty ("shall", "must", "is required to", or an instruction such as
  "Obtain ..." / "Ensure ..." that the extractor wrote from a duty);
- reject: it plainly isn't a duty: who the directions apply to, a definition, a bare
  permission or option, an exemption, commencement or repeal, or a rule of interpretation;
- leave: anything in between (a permission with limits attached, wording with no clear
  verb), so a person decides.

Non-duty rules look at the first sentence only, so "Issuer shall provide options ...
Customers shall be allowed to change them" stays a duty. Every decision is stored with its
reason as the review note, and a batch can be undone from /admin/review (Recent approvals).
"""

import re
from typing import Literal

Decision = Literal["approve", "reject", "leave"]

_I = re.IGNORECASE

APPLIES = re.compile(
    r"\b(these|this|the) (master )?directions? (shall|will|would) (be )?appl(y|icable)\b"
    r"|^(these|this) directions? (are|is) applicable\b"
    r"|\bshall be considered as (REs?|regulated entit)",
    _I,
)
# A duty stated before any permission: "Issuer shall introduce a system ... permitted only by".
_DUTY_VERB = re.compile(
    r"\b(shall|must)\b"
    r"(?! (?:be )?(?:permitted|allowed|free|exempt))"
    r"(?!,? at (?:their|its|the) (?:own )?(?:option|discretion))",
    _I,
)
# Rights given to customers put a duty on the entity: a person words that.
_CUSTOMER_RIGHT = re.compile(
    r"^(the )?(holders?|customers?|borrowers?|users?|beneficiar(y|ies)|merchants?)\b", _I
)
COMMENCEMENT = re.compile(
    r"\bshall come into (force|effect)\b|\bshall be called\b|\bcome into force\b", _I
)
REPEAL = re.compile(
    r"\bnotwithstanding the repeal\b|\b(are|is) hereby repealed\b|\bstands? (repealed|withdrawn)\b"
    r"|\bshall stand (repealed|withdrawn)\b",
    _I,
)
DEFINITION = re.compile(
    r"^[^.;]{0,100}[\"“”'’]\s*(shall )?(means?|includes?)\b|\bshall mean\b"
    r"|\bshall have the (same )?meanings?\b|\bunless the context otherwise requires\b"
    r"|\bis defined as\b|\bshall be as defined\b|\bunder the term\b|\bfollowing definitions\b",
    _I,
)
INTERPRETATION = re.compile(
    r"\bwithout derogation\b|^(the above|these) instructions shall be\b"
    r"|^notwithstanding the mode\b",
    _I,
)
EXEMPTION = re.compile(r"\b(shall|will) (remain |be )?exempt(ed)?\b|\bare exempt(ed)?\b", _I)
PERMISSION = re.compile(
    r"\b(shall|will|are|is) (be )?(permitted|allowed|free) to\b|\bshall be permitted\b"
    r"|\bat (their|its|the) (own )?(option|discretion)\b|\b(have|has) the option\b",
    _I,
)
# A permission with limits or conditions attached is really a limit: leave it to a person.
CONDITIONS = re.compile(
    r"\bsubject to\b|\blimit|\bnot exceed|\bup ?to\b|\bonly\b|\bmaximum\b|\bminimum\b"
    r"|\bcondition|\bprovided (that|it)\b|\bwithin\b|\bafter (obtaining|completing)\b",
    _I,
)
PROHIBITION = re.compile(r"\b(shall|will|must|may) not\b|\bnot be permitted\b|\bno further\b", _I)

DUTY = re.compile(
    r"\b(shall|must)\b|\b(is|are) required to\b|\b(is|are) (obliged|mandated) to\b"
    r"|\b(is|are) prohibited\b",
    _I,
)
# The extractor writes many duties as an instruction: "Obtain ...", "Duly record ...".
_ADVERB = (
    r"(?:(?:also|duly|properly|necessarily|closely|immediately|appropriately|digitally|strictly|"
    r"promptly|regularly|periodically|adequately|clearly|only|always|carefully|independently|"
    r"separately|expeditiously|suitably) )?"
)
IMPERATIVE = re.compile(
    rf"^{_ADVERB}(obtain|ensure|verify|maintain|keep|undertake|have|open|put|carry out|conduct|"
    r"report|furnish|submit|file|inform|intimate|notify|disclose|display|publish|provide|"
    r"record|retain|preserve|review|monitor|appoint|designate|nominate|frame|formulate|adopt|"
    r"implement|lay down|establish|set up|take|apply|perform|check|identify|screen|freeze|"
    r"block|close|refuse|reject|disallow|not|do not|never|follow|comply|adhere|update|"
    r"re-?verify|seek|send|issue|advise|communicate|finance|exercise|evaluate|assess|train|"
    r"share|redress|resolve|settle|refund|credit|reverse|reimburse|pay|collect|capture|store|"
    r"use|ascertain|satisfy|determine|classify|categori[sz]e|treat|flag|mark|track|document|"
    r"prepare|place|make|give|get|fix|limit|restrict|cap|segregate|reconcile|audit|test|bring|"
    r"sanction|mitigate|roll out|initiate|vary|certify|operate|examine|allot|accompany|be|"
    r"endeavou?r|develop|control|visit|fill|sign|cause|move|devise|define|specify|lodge|"
    r"register|obtain|confirm|validate|authenticate|encrypt|protect|secure|backup|back up|"
    r"escalate|investigate|act|respond|acknowledge|exclude|include|convert|stop|suspend|"
    r"terminate|discontinue|cease|avoid|prevent|guard|deploy|install|integrate|adopt|"
    r"incorporate|link|seed|mask|delete|destroy|purge|archive|label|tag|notify)\b",
    _I,
)


_LABEL = re.compile(r"^(explanation|note|illustration)\s*(\(?\d+\)?)?\s*[:\-–]\s*", _I)


def _first_sentence(text: str) -> str:
    text = _LABEL.sub("", text)  # "Explanation: X shall be ..." is about X
    return re.split(r"(?<=[.;:])\s+(?=[A-Z(])", text, maxsplit=1)[0]


def classify(action: str) -> tuple[Decision, str]:
    """(decision, reason) for one extracted obligation's wording."""
    text = " ".join(action.split())
    if not text:
        return "leave", "empty wording: needs a person"
    first = _first_sentence(text)
    if APPLIES.search(first):
        return "reject", "says who the directions apply to, not a duty"
    if COMMENCEMENT.search(first):
        return "reject", "commencement or title clause, not a duty"
    if REPEAL.search(first):
        return "reject", "repeal or saving clause, not a duty"
    definition = DEFINITION.search(first)
    duty_first = _DUTY_VERB.search(first)
    prohibition = PROHIBITION.search(first)
    # "X shall not be related parties, where "related party" means": the duty comes first.
    if definition and not (prohibition and prohibition.start() < definition.end()):
        return "reject", "a definition, not a duty"
    if INTERPRETATION.search(first):
        return "reject", "a rule of interpretation, not a duty"
    if EXEMPTION.search(first) and not PROHIBITION.search(first):
        return "reject", "an exemption, not a duty"
    perm = PERMISSION.search(first)
    if (
        perm
        and not PROHIBITION.search(first)
        and not IMPERATIVE.match(text)
        and not (duty_first and duty_first.start() < perm.start())
    ):
        if CONDITIONS.search(text) or _CUSTOMER_RIGHT.match(text):
            return "leave", "a permission with limits or conditions: needs a person"
        return "reject", "a permission or option, not a duty"
    if DUTY.search(text):
        return "approve", "states a duty (shall / must / is required to)"
    if IMPERATIVE.match(text):
        return "approve", "states a duty (written as an instruction)"
    return "leave", "no clear duty or non-duty wording: needs a person"


RULE_NOTE = "Rule check: "


def plan(factory, recheck: bool = False) -> list[dict[str, object]]:  # type: ignore[no-untyped-def]
    """Every obligation waiting for review in a direction in force, in document and paragraph
    order, with the rule decision and its reason.

    With recheck, instead: obligations an earlier rule check decided (review note "Rule
    check: ...") whose decision the current rules would change. Decisions a person made
    are never touched."""
    from sqlalchemy import select

    from reglens_core.db.in_force import document_in_force
    from reglens_core.db.models import Document, Obligation, Paragraph
    from reglens_core.db.vocab import ReviewStatus

    if recheck:
        where = Obligation.status.in_(
            [ReviewStatus.APPROVED.value, ReviewStatus.REJECTED.value]
        ) & Obligation.review_note.startswith(RULE_NOTE)
    else:
        where = Obligation.status == ReviewStatus.PENDING_REVIEW.value
    with factory() as s:
        rows = s.execute(
            select(Obligation.id, Obligation.action, Obligation.status, Paragraph.para_no,
                   Document.id, Document.title)
            .join(Paragraph, Paragraph.id == Obligation.paragraph_id)
            .join(Document, Document.id == Paragraph.document_id)
            .where(where, document_in_force())
            .order_by(Document.id, Paragraph.position, Obligation.id)
        ).all()  # fmt: skip
    was = {ReviewStatus.APPROVED.value: "approve", ReviewStatus.REJECTED.value: "reject"}
    out = []
    for oid, action, status, para_no, doc_id, title in rows:
        decision, reason = classify(action)
        if recheck and was.get(status) == decision:
            continue
        out.append(
            {"id": oid, "document_id": doc_id, "document": title, "para_no": para_no,
             "action": action, "decision": decision, "reason": reason, "status": status}
        )  # fmt: skip
    return out


def apply(factory, decisions: list[dict[str, object]], reviewer_id) -> dict[str, int]:  # type: ignore[no-untyped-def]
    """Decide as planned, one transaction per direction, in plan order. An obligation is
    changed only if its status is still the one planned from, so a person's decision made in
    the meantime wins. "leave" keeps a waiting one in the queue, and sends a rechecked one
    back to it."""
    from datetime import UTC, datetime

    from sqlalchemy import select

    from reglens_core.db.models import Obligation
    from reglens_core.db.vocab import ReviewStatus

    counts = {"approve": 0, "reject": 0, "leave": 0, "skipped": 0}
    status = {
        "approve": ReviewStatus.APPROVED.value,
        "reject": ReviewStatus.REJECTED.value,
        "leave": ReviewStatus.PENDING_REVIEW.value,
    }
    by_doc: dict[object, list[dict[str, object]]] = {}
    for d in decisions:
        by_doc.setdefault(d["document_id"], []).append(d)
    for items in by_doc.values():
        with factory.begin() as s:
            ids = [d["id"] for d in items]
            obs = {
                o.id: o
                for o in s.scalars(
                    select(Obligation).where(Obligation.id.in_(ids)).with_for_update()
                )
            }
            for d in items:
                kind = str(d["decision"])
                o = obs.get(d["id"])  # type: ignore[arg-type]
                if o is None or o.status != d.get("status", ReviewStatus.PENDING_REVIEW.value):
                    counts["skipped"] += 1
                    continue
                counts[kind] += 1
                if o.status == status[kind]:
                    continue  # left waiting
                o.status = status[kind]
                if kind == "leave":  # back to the queue, undecided
                    o.review_note = None
                    o.reviewed_by_id = None
                    o.reviewed_at = None
                else:
                    o.review_note = f"{RULE_NOTE}{d['reason']}"
                    o.reviewed_by_id = reviewer_id
                    o.reviewed_at = datetime.now(UTC)
    return counts
