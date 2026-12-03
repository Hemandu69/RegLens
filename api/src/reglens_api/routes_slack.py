"""POST /slack/command: the /reglens slash command.

    /reglens how long must KYC records be kept?
    /reglens nbfc: what is the cooling-off period on a digital loan?

Slack signs every request; this checks the signature with SLACK_SIGNING_SECRET and refuses
requests older than five minutes (replays). Slack wants a reply within three seconds, so
it acknowledges at once and posts the cited answer to Slack's response_url when ready,
only ever to hooks.slack.com (a forged URL can't make RegLens call anywhere else).
Answers are visible to the person who asked. Questions are logged like anonymous ones on
the website (the public demo organisation), and rate-limited per Slack user.
"""

import hashlib
import hmac
import logging
import re
import time
from datetime import date
from typing import Any
from urllib.parse import parse_qs, quote, urlsplit

import httpx
from fastapi import APIRouter, BackgroundTasks, HTTPException, Request

from reglens_api import guide
from reglens_api.notify import site
from reglens_api.ratelimit import ask_limiter
from reglens_core.answering import answer_question
from reglens_core.answering.answer import AnswerResult
from reglens_core.answering.log import ensure_demo_org, log_answer
from reglens_core.config import settings
from reglens_core.retrieval import Filters

log = logging.getLogger("reglens.slack")
router = APIRouter()
MAX_AGE_S = 300
PER_HOUR = 20
DISCLAIMER = "A research assistant, not legal advice. Check the official text."
SLACK_HOSTS = {"hooks.slack.com"}
PREFIXES = {
    "bank": "bank",
    "banks": "bank",
    "nbfc": "digital_lender",
    "lender": "digital_lender",
    "digital lender": "digital_lender",
    "pa": "payment_aggregator",
    "payment aggregator": "payment_aggregator",
    "ppi": "ppi_issuer",
    "wallet": "ppi_issuer",
}
HELP = (
    "Ask what the RBI directions say, and get every line cited to its paragraph.\n"
    "• `/reglens how long must KYC records be kept?`\n"
    "• `/reglens nbfc: what is the cooling-off period on a digital loan?` "
    "(also `bank:`, `pa:`, `ppi:`)\n"
    "Covers KYC, digital lending, payment aggregators, prepaid instruments, fair conduct, "
    "outsourcing and fraud risk. Ask how to use RegLens too, e.g. "
    "`/reglens how do I subscribe?`. A research assistant, not legal advice."
)


# Same rules as the website (web/src/lib/command.ts): greetings get the help text, questions
# about RegLens itself get the coverage list. Neither is searched or sent to an LLM.
GREETING = re.compile(r"^(help|\?|hi|hello|hey|thanks|thank you|ok|okay)\W*$", re.I)
ABOUT = re.compile(
    r"^(?:what|which)(?: (?:topics|rules|directions|regulations|areas|subjects|things|questions))?"
    r" (?:do|can|does) (?:you|reglens|it) (?:cover|know|answer|handle|do|help with)\b"
    r"|^(?:what(?:'s| is) covered|coverage|what can i ask"
    r"|what are you|who are you|what is reglens)\b",
    re.I,
)
COVERAGE = (
    "I answer questions about these RBI directions, citing the paragraph for every line:\n"
    "• KYC (the Commercial Banks and NBFC KYC Directions, 2025)\n"
    "• Digital lending (Chapter III of the NBFC and Commercial Banks Credit Facilities "
    "Directions, 2025)\n"
    "• Fair conduct (NBFC Responsible Business Conduct Directions, 2025)\n"
    "• Outsourcing (Managing Risks in Outsourcing Directions, 2025)\n"
    "• Fraud risk (Fraud Risk Management Directions, 2026)\n"
    "• Payment aggregators (Regulation of Payment Aggregators Directions, 2025)\n"
    "• Wallets and prepaid instruments (Master Directions on PPIs, 2021)\n"
    "Try `/reglens how long must KYC records be kept?`"
)


def verify(
    secret: str, timestamp: str, body: bytes, signature: str, now: float | None = None
) -> bool:
    """Slack's v0 signature: HMAC-SHA256 of 'v0:{timestamp}:{body}', and a fresh timestamp."""
    try:
        if abs((now or time.time()) - int(timestamp)) > MAX_AGE_S:
            return False
    except ValueError:
        return False
    base = b"v0:" + timestamp.encode() + b":" + body
    expected = "v0=" + hmac.new(secret.encode(), base, hashlib.sha256).hexdigest()
    return hmac.compare_digest(expected, signature)


def parse(text: str) -> tuple[str | None, str]:
    """('digital_lender', 'what is ...') from 'nbfc: what is ...'; no prefix means any business."""
    head, sep, rest = text.partition(":")
    business = PREFIXES.get(head.strip().lower()) if sep else None
    return (business, rest.strip()) if business else (None, text.strip())


def safe_response_url(url: str) -> bool:
    parts = urlsplit(url)
    return parts.scheme == "https" and parts.hostname in SLACK_HOSTS


def _link(url: str, label: str) -> str:
    return f"<{url}|{label.replace('>', '›').replace('<', '‹').replace('|', '¦')}>"


def _text(s: str) -> str:
    """Escape Slack mrkdwn control characters in text from the directions or the model."""
    return s.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")


def blocks(result: AnswerResult, base: str) -> dict[str, Any]:
    """The answer as Slack Block Kit: claims with paragraph links, sources, the disclaimer."""
    labels = {f"S{i + 1}": h for i, h in enumerate(result.sources)}

    def cite(h) -> str:  # type: ignore[no-untyped-def]
        return _link(f"{base}/documents/{h.document_id}?para={h.paragraph_id}", f"¶{h.para_no}")

    when = (
        "Rules in force today"
        if result.as_of == date.today()
        else f"Rules in force on {result.as_of:%d %b %Y}"
    )
    out: list[dict[str, Any]] = [
        {"type": "context", "elements": [{"type": "mrkdwn", "text": when}]},
        {"type": "section", "text": {"type": "mrkdwn", "text": f"*{_text(result.question)}*"}},
    ]
    if result.status == "answered" and result.claims:
        lines = []
        for c in result.claims:
            refs = " ".join(cite(labels[lb]) for lb in c.sources if lb in labels)
            lines.append(f"{_text(c.text)} {refs}".strip())
        out.append(
            {"type": "section", "text": {"type": "mrkdwn", "text": "\n\n".join(lines)[:2900]}}
        )
        cited = [labels[lb] for c in result.claims for lb in c.sources if lb in labels]
        seen, sources = set(), []
        for h in cited:
            if h.paragraph_id not in seen:
                seen.add(h.paragraph_id)
                title = h.document_title.split(" (Updated")[0]
                sources.append(f"{cite(h)} {_text(title)}" + (f", {h.ref_no}" if h.ref_no else ""))
        if sources:
            out.append(
                {
                    "type": "context",
                    "elements": [{"type": "mrkdwn", "text": "\n".join(sources)[:1900]}],
                }
            )
    else:
        message = {
            "not_covered": "The directions RegLens holds don't answer this.",
            "unsupported": "RegLens couldn't verify every line of its draft, so it isn't shown.",
            "unavailable": "Answering is paused right now. Try again later.",
        }.get(result.status, "RegLens couldn't answer that.")
        out.append({"type": "section", "text": {"type": "mrkdwn", "text": message}})
    ask_link = _link(f"{base}/?q={quote(result.question)}", "Open in RegLens")
    out.append(
        {
            "type": "context",
            "elements": [
                {
                    "type": "mrkdwn",
                    "text": f"{ask_link} · {DISCLAIMER}",
                }
            ],
        }
    )
    return {"response_type": "ephemeral", "replace_original": True, "blocks": out,
            "text": _text(result.claims[0].text if result.claims else result.question)}  # fmt: skip


def post(url: str, payload: dict[str, Any]) -> None:
    if not safe_response_url(url):
        log.warning("refused a non-Slack response_url")
        return
    try:
        httpx.post(url, json=payload, timeout=10).raise_for_status()
    except httpx.HTTPError as exc:
        log.warning("Slack reply failed: %s", exc.__class__.__name__)


def build(get_factory, get_embedder, get_reranker, get_provider, get_cache) -> APIRouter:  # type: ignore[no-untyped-def]
    def answer(question: str, business: str | None, response_url: str, deps: dict) -> None:  # type: ignore[type-arg]
        try:
            factory = deps["factory"]
            filters = Filters(as_of=date.today(), business_type=business)
            with factory() as s:
                result = answer_question(
                    s, question, deps["provider"], deps["embedder"], deps["reranker"], filters,
                    cache=deps["cache"],
                )  # fmt: skip
            log_answer(factory, ensure_demo_org(factory), result, filters)
            post(response_url, blocks(result, site()))
        except Exception as exc:  # noqa: BLE001 - tell the person rather than go silent
            log.warning("Slack answer failed: %s", exc.__class__.__name__)
            post(
                response_url,
                {
                    "response_type": "ephemeral",
                    "text": "RegLens couldn't answer that right now. Try again in a minute.",
                },
            )

    @router.post("/slack/command")
    async def command(request: Request, tasks: BackgroundTasks) -> dict[str, Any]:
        secret = settings.slack_signing_secret
        if not secret or not secret.get_secret_value():
            raise HTTPException(404, "Slack isn't set up")
        body = await request.body()
        if not verify(
            secret.get_secret_value(),
            request.headers.get("x-slack-request-timestamp", ""),
            body,
            request.headers.get("x-slack-signature", ""),
        ):
            raise HTTPException(401, "bad Slack signature")
        form = {k: v[0] for k, v in parse_qs(body.decode()).items()}
        text = form.get("text", "").strip()
        if not text or GREETING.match(text):
            return {"response_type": "ephemeral", "text": HELP}
        business, question = parse(text)
        if ABOUT.match(question):
            return {"response_type": "ephemeral", "text": COVERAGE}
        if topic := guide.find(question):  # "how do I subscribe?": about RegLens, not RBI
            return {"response_type": "ephemeral", "text": guide.as_text(topic, site())}
        if len(question.split()) < 2:
            return {"response_type": "ephemeral", "text": HELP}
        who = f"slack:{form.get('team_id', '?')}:{form.get('user_id', '?')}"
        if not ask_limiter.allow(who, PER_HOUR):
            return {
                "response_type": "ephemeral",
                "text": "That's a lot of questions in an hour. Try again later.",
            }
        url = form.get("response_url", "")
        if not safe_response_url(url):
            raise HTTPException(400, "unexpected response_url")
        # Resolve the pipeline the way FastAPI resolves dependencies (tests override them).
        over = request.app.dependency_overrides
        deps = {
            name: over.get(fn, fn)()
            for name, fn in (("factory", get_factory), ("embedder", get_embedder),
                             ("reranker", get_reranker), ("provider", get_provider),
                             ("cache", get_cache))
        }  # fmt: skip
        tasks.add_task(answer, question[:1000], business, url, deps)
        return {
            "response_type": "ephemeral",
            "text": f"Reading the directions in force… _{_text(question[:200])}_",
        }

    return router
