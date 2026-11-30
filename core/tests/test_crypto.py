"""Encryption at rest: round trip, plain text passes through, wrong keys fail loudly."""

import base64
import os

import pytest
from pydantic import SecretStr

from reglens_core import crypto
from reglens_core.config import settings


def _key() -> SecretStr:
    return SecretStr(base64.b64encode(os.urandom(32)).decode())


def test_seal_and_unseal(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(settings, "data_encryption_key", _key())
    sealed = crypto.seal("Ask ops for the V-CIP log")
    assert sealed and sealed.startswith("enc:v1:") and "V-CIP" not in sealed
    assert crypto.seal("Ask ops for the V-CIP log") != sealed  # fresh nonce each time
    assert crypto.seal(sealed) == sealed  # never sealed twice
    assert crypto.unseal(sealed) == "Ask ops for the V-CIP log"
    assert crypto.unseal("written before encryption") == "written before encryption"
    assert crypto.seal(None) is None and crypto.seal("") == ""


def test_without_a_key_text_stays_plain_and_sealed_text_is_refused(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(settings, "data_encryption_key", _key())
    sealed = crypto.seal("secret note")
    monkeypatch.setattr(settings, "data_encryption_key", None)
    assert crypto.seal("plain") == "plain"
    with pytest.raises(crypto.CryptoError):
        crypto.unseal(sealed)
    monkeypatch.setattr(settings, "data_encryption_key", _key())  # a different key
    with pytest.raises(crypto.CryptoError):
        crypto.unseal(sealed)


def test_bad_keys_are_rejected(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(settings, "data_encryption_key", SecretStr("dG9vIHNob3J0"))
    with pytest.raises(crypto.CryptoError):
        crypto.seal("x")
