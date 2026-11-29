"""The signed X-RegLens-User token: only the Next.js server, holding the secret, can mint one."""

import time

import pytest

from reglens_api.auth import MAX_TOKEN_AGE_S, sign, verify

SECRET = b"test-secret-not-used-anywhere-else"


def test_round_trip() -> None:
    payload = {"sub": "u1", "org": None, "exp": int(time.time()) + 60}
    assert verify(sign(payload, SECRET), SECRET) == payload


def test_rejects_another_secret() -> None:
    token = sign({"sub": "u1", "exp": int(time.time()) + 60}, SECRET)
    with pytest.raises(ValueError, match="signature"):
        verify(token, b"some-other-secret")


def test_rejects_edited_payload() -> None:
    # Swapping in another user's payload while keeping the old signature must fail.
    token = sign({"sub": "u1", "exp": int(time.time()) + 60}, SECRET)
    other = sign({"sub": "u2", "exp": int(time.time()) + 60}, SECRET)
    forged = other.split(".")[0] + "." + token.split(".")[1]
    with pytest.raises(ValueError, match="signature"):
        verify(forged, SECRET)


def test_rejects_expired_token() -> None:
    now = time.time()
    token = sign({"sub": "u1", "exp": int(now) - 1}, SECRET)
    with pytest.raises(ValueError, match="expired"):
        verify(token, SECRET, now=now)


def test_rejects_token_that_lives_too_long() -> None:
    # A token valid for a day would be a long-lived credential if it leaked.
    now = time.time()
    token = sign({"sub": "u1", "exp": int(now) + MAX_TOKEN_AGE_S + 3600}, SECRET)
    with pytest.raises(ValueError, match="long-lived"):
        verify(token, SECRET, now=now)


@pytest.mark.parametrize("token", ["", "no-dot-here", "abc.def"])
def test_rejects_malformed(token: str) -> None:
    with pytest.raises(ValueError):
        verify(token, SECRET)


def test_signed_requests_gate_ask_and_search(monkeypatch: pytest.MonkeyPatch) -> None:
    from fastapi.testclient import TestClient
    from pydantic import SecretStr

    from reglens_api.main import app
    from reglens_core.config import settings

    monkeypatch.setattr(settings, "internal_api_secret", SecretStr(SECRET.decode()))
    monkeypatch.setattr(settings, "require_signed_requests", True)
    client = TestClient(app)
    assert client.get("/search", params={"q": "records"}).status_code == 401
    assert client.post("/ask", json={"question": "How long are records kept?"}).status_code == 401
    assert client.get("/health").status_code == 200  # monitoring stays open
