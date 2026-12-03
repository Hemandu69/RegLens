"""How-to questions about RegLens get the guide; questions about RBI rules never do."""

import json
from pathlib import Path

import pytest

from reglens_api import guide

ROOT = Path(__file__).resolve().parents[2]

HOW_TO = {
    "how do i subscribe": "digest",
    "how do I unsubscribe": "digest",
    "where is the weekly digest": "digest",
    "how can I get notifications": "alerts",
    "notify me when KYC rules change": "alerts",
    "I want email alerts": "alerts",
    "how can we know when a rule changes": "alerts",
    "how do I get notified when rules change?": "alerts",
    "keep me updated on KYC changes": "alerts",
    "how can I stay up to date with RBI rules": "alerts",
    "what changed this week": "changes",
    "what's new": "changes",
    "how do I follow a paragraph": "follow",
    "where is the tracker": "tracker",
    "how to assign an owner": "tracker",
    "how do i export the tracker to excel": "export",
    "can i download a csv": "export",
    "how to add deadlines to my calendar": "calendar",
    "how do I invite my team": "org",
    "how do i create an organisation": "org",
    "how do i sign in": "signin",
    "do i need an account": "signin",
    "how do I check my policy against the rules": "gapcheck",
    "how to share this answer": "share",
    "where are my past questions": "history",
    "is there an rss feed": "rss",
    "does it work in slack": "slack",
    "how do i report a bug": "contact",
    "where can I read the full text of the KYC directions": "read",
    "how do I use this": "usage",
    "how does reglens work": "usage",
    "get started": "usage",
}

RULE_QUESTIONS = [
    "what is the cooling-off period for digital loans",
    "how should banks notify customers of unauthorised transactions",
    "within a calendar month what must the PA report",
    "what are the rules on export credit",
    "what is contact point verification",
    "how to register as a payment aggregator",
    "can banks share KYC data with third parties",
    "how often should the board review the policy",
    "what report must be submitted to the board on frauds",
    "how to use Aadhaar for KYC",
    "what are SMS alerts requirements for PPIs",
    "which organisations are regulated entities",
    "can the organisation outsource internal audit",
    "what is the password policy for PPI",
    "what is the minimum net worth for a PA",
    "when must KYC be updated for high-risk customers",
    "how should a bank report fraud to RBI",
    "how do I open a small account",
    "what is the limit for cash withdrawal from a PPI",
    "can a NBFC send loan statements by email",
    "is a key fact statement required for digital loans",
    "how long should records be kept",
    "how to start a payment aggregator business",
    "how should alerts be sent for transactions",
    "what is new account opening procedure under KYC",
    "must the customer be informed before a loan is recalled",
    "when should the borrower be notified of a rate change",
]


@pytest.mark.parametrize(("question", "topic"), HOW_TO.items())
def test_how_to_questions_get_the_right_guide(question: str, topic: str) -> None:
    found = guide.find(question)
    assert found is not None and found["id"] == topic


@pytest.mark.parametrize("question", RULE_QUESTIONS)
def test_rule_questions_go_to_the_answer_pipeline(question: str) -> None:
    assert guide.find(question) is None


def test_every_guide_link_is_a_page_on_the_site() -> None:
    app = ROOT / "web" / "src" / "app"
    for t in json.loads((ROOT / "api/src/reglens_api/guide.json").read_text("utf-8"))["topics"]:
        for _, href in t["links"]:
            path = href.split("#")[0].strip("/")
            route = app / path if path else app
            assert (route / "page.tsx").exists() or (route / "route.ts").exists(), href


def test_api_copy_matches_the_web_guide() -> None:
    web = (ROOT / "web/src/lib/guide.json").read_text("utf-8")
    api = (ROOT / "api/src/reglens_api/guide.json").read_text("utf-8")
    assert json.loads(web) == json.loads(api), "copy web/src/lib/guide.json to the API"


def test_slack_text_links_to_the_site() -> None:
    topic = guide.find("how do i subscribe")
    assert topic is not None
    assert "<https://example.org/digest|" in guide.as_text(topic, "https://example.org")
