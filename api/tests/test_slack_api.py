"""The /reglens Slack command: signed requests only, a quick acknowledgement, the cited
answer posted back to Slack (and only to Slack), and Slack's markup escaped."""

import hashlib
import hmac
import time
from collections.abc import Iterator
from datetime import date
from typing import Any
from urllib.parse import urlencode

import pytest
from fastapi.testclient import TestClient
from pydantic import SecretStr
from sqlalchemy.orm import Session, sessionmaker

from reglens_api import routes_slack
from reglens_api.main import app, get_cache, get_embedder, get_factory, get_provider, get_reranker
from reglens_api.ratelimit import ask_limiter
from reglens_core.answering.answer import AnswerResult
from reglens_core.config import settings
from reglens_core.retrieval import HashEmbedder

SECRET = "slack-test-secret"
HOOK = "https://hooks.slack.com/commands/T1/123/abc"


def signed(
    form: dict[str, str], secret: str = SECRET, age: int = 0
) -> tuple[bytes, dict[str, str]]:
    body = urlencode(form).encode()
    ts = str(int(time.time()) - age)
    sig = (
        "v0="
        + hmac.new(secret.encode(), b"v0:" + ts.encode() + b":" + body, hashlib.sha256).hexdigest()
    )
    headers = {
        "x-slack-request-timestamp": ts,
        "x-slack-signature": sig,
        "content-type": "application/x-www-form-urlencoded",
    }
    return body, headers


@pytest.fixture
def client(
    session_factory: sessionmaker[Session], monkeypatch: pytest.MonkeyPatch
) -> Iterator[tuple[TestClient, list[tuple[str, dict[str, Any]]]]]:
    monkeypatch.setattr(settings, "slack_signing_secret", SecretStr(SECRET))
    posted: list[tuple[str, dict[str, Any]]] = []
    monkeypatch.setattr(routes_slack, "post", lambda url, payload: posted.append((url, payload)))
    app.dependency_overrides.update(
        {
            get_factory: lambda: session_factory,
            get_cache: lambda: None,
            get_embedder: HashEmbedder,
            get_reranker: lambda: None,
            get_provider: lambda: None,
        }
    )
    ask_limiter.reset()
    yield TestClient(app), posted
    app.dependency_overrides.clear()
    ask_limiter.reset()


def test_only_signed_fresh_requests(client, monkeypatch: pytest.MonkeyPatch) -> None:  # type: ignore[no-untyped-def]
    c, posted = client
    form = {
        "text": "how long are KYC records kept?",
        "response_url": HOOK,
        "user_id": "U1",
        "team_id": "T1",
    }
    body, h = signed(form, secret="wrong")
    assert c.post("/slack/command", content=body, headers=h).status_code == 401
    body, h = signed(form, age=600)  # a replayed request
    assert c.post("/slack/command", content=body, headers=h).status_code == 401
    body, h = signed(form)
    h["x-slack-request-timestamp"] = "yesterday"
    assert c.post("/slack/command", content=body, headers=h).status_code == 401
    assert posted == []
    monkeypatch.setattr(settings, "slack_signing_secret", None)
    body, h = signed(form)
    assert c.post("/slack/command", content=body, headers=h).status_code == 404  # not set up


def test_acknowledges_then_posts_the_answer_to_slack_only(client) -> None:  # type: ignore[no-untyped-def]
    c, posted = client
    body, h = signed({"text": "nbfc: how long are KYC records kept?", "response_url": HOOK,
                      "user_id": "U1", "team_id": "T1"})  # fmt: skip
    res = c.post("/slack/command", content=body, headers=h)
    assert res.status_code == 200 and res.json()["text"].startswith("Reading the directions")
    assert len(posted) == 1 and posted[0][0] == HOOK  # the answer, posted in the background
    payload = posted[0][1]
    assert payload["response_type"] == "ephemeral"
    assert "Open in RegLens" in str(payload["blocks"])

    body, h = signed({"text": "what is V-CIP?", "response_url": "https://evil.example/hook"})
    assert c.post("/slack/command", content=body, headers=h).status_code == 400  # no SSRF
    body, h = signed({"text": "help", "response_url": HOOK})
    assert "/reglens" in c.post("/slack/command", content=body, headers=h).json()["text"]
    for about in ("what do you cover", "nbfc: what topics do you cover?", "what can I ask"):
        body, h = signed({"text": about, "response_url": HOOK})
        reply = c.post("/slack/command", content=body, headers=h).json()["text"]
        assert "Payment aggregators" in reply
    before = len(posted)
    body, h = signed({"text": "how do I subscribe to updates?", "response_url": HOOK})
    reply = c.post("/slack/command", content=body, headers=h).json()["text"]
    assert "/digest|" in reply and len(posted) == before  # a how-to: no answer pipeline run


def test_prefixes_and_urls() -> None:
    assert routes_slack.parse("NBFC: what is the cooling-off period?") == (
        "digital_lender", "what is the cooling-off period?"
    )  # fmt: skip
    assert routes_slack.parse("what is a KFS: in short?") == (None, "what is a KFS: in short?")
    assert routes_slack.safe_response_url(HOOK)
    assert not routes_slack.safe_response_url("http://hooks.slack.com/x")
    assert not routes_slack.safe_response_url("https://hooks.slack.com.evil.example/x")


def test_blocks_escape_slack_markup() -> None:
    result = AnswerResult(status="not_covered", question="<!channel> & <@U1>?", as_of=date.today())
    text = str(routes_slack.blocks(result, "https://reglens.example"))
    assert "<!channel>" not in text and "&lt;!channel&gt;" in text
    assert routes_slack.verify("s", "1", b"x", "v0=bad", now=1) is False


def test_answered_claims_link_to_their_paragraphs() -> None:
    from reglens_core.answering.answer import Claim
    from reglens_core.retrieval.search import Hit

    hit = Hit(chunk_id=1, paragraph_id=4664, document_id=35, para_no="6(2)", heading_path=None,
              text="Give not less than 21 days to respond.", document_title="NBFC Fraud Risk "
              "Management Directions, 2026", document_url="https://rbi.org.in/x",
              ref_no="RBI/DoS/2026-27/463", effective_from=date(2026, 7, 31), effective_to=None,
              has_newer_version=False, applies_to_confirmed=True)  # fmt: skip
    result = AnswerResult(status="answered", question="Time to answer a show cause notice?",
                          as_of=date.today(), sources=[hit],
                          claims=[Claim("Not less than 21 days.", ["S1"])])  # fmt: skip
    payload = routes_slack.blocks(result, "https://reglens.example")
    text = str(payload["blocks"])
    assert "Not less than 21 days. <https://reglens.example/documents/35?para=4664|¶6(2)>" in text
    assert "RBI/DoS/2026-27/463" in text and payload["text"] == "Not less than 21 days."
