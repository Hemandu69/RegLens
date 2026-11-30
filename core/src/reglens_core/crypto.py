"""Encryption at rest for the free text people type that RegLens doesn't need to search:
tracker notes and contact-form messages.

AES-256-GCM with DATA_ENCRYPTION_KEY. Stored form: "enc:v1:" + base64(nonce + ciphertext).
Text without that prefix is plain (written before encryption was turned on, or with no key
set) and is returned as is, so turning encryption on needs no downtime; run
`reglens-ingest encrypt-at-rest` once to seal the old rows.

The database is also encrypted on disk by the host (Neon) and reached only over TLS; this
layer means a leaked backup or a read-only SQL slip still doesn't show the notes.
"""

import base64
import binascii
import os
from functools import lru_cache

from cryptography.hazmat.primitives.ciphers.aead import AESGCM

from reglens_core.config import settings

PREFIX = "enc:v1:"


class CryptoError(Exception):
    pass


@lru_cache(maxsize=4)
def _cipher(key_b64: str) -> AESGCM:
    try:
        key = base64.b64decode(key_b64, validate=True)
    except (binascii.Error, ValueError) as exc:
        raise CryptoError("DATA_ENCRYPTION_KEY isn't valid base64") from exc
    if len(key) != 32:
        raise CryptoError("DATA_ENCRYPTION_KEY must be 32 bytes (base64 of os.urandom(32))")
    return AESGCM(key)


def _key() -> AESGCM | None:
    k = settings.data_encryption_key
    return _cipher(k.get_secret_value()) if k and k.get_secret_value() else None


def enabled() -> bool:
    return _key() is not None


def is_sealed(value: str | None) -> bool:
    return bool(value) and value.startswith(PREFIX)  # type: ignore[union-attr]


def seal(value: str | None) -> str | None:
    """Encrypt (when a key is set). None and "" pass through; sealed text isn't re-sealed."""
    aes = _key()
    if aes is None or not value or is_sealed(value):
        return value
    nonce = os.urandom(12)
    ct = aes.encrypt(nonce, value.encode("utf-8"), PREFIX.encode())
    return PREFIX + base64.b64encode(nonce + ct).decode("ascii")


def unseal(value: str | None) -> str | None:
    """Decrypt sealed text; plain text comes back unchanged."""
    if not is_sealed(value):
        return value
    aes = _key()
    if aes is None:
        raise CryptoError("this text is encrypted but DATA_ENCRYPTION_KEY isn't set")
    raw = base64.b64decode(value[len(PREFIX) :])  # type: ignore[index]
    try:
        return aes.decrypt(raw[:12], raw[12:], PREFIX.encode()).decode("utf-8")
    except Exception as exc:  # InvalidTag: wrong key or tampered
        raise CryptoError("couldn't decrypt: wrong DATA_ENCRYPTION_KEY or damaged text") from exc


def encrypt_existing(factory) -> dict[str, int]:  # type: ignore[no-untyped-def]
    """Seal tracker notes and contact messages stored as plain text. Idempotent. Runs as the
    database owner (not through org_session) because it touches every organisation's rows."""
    from sqlalchemy import select

    from reglens_core.db.models import ContactMessage, OrgObligation

    if not enabled():
        raise CryptoError("set DATA_ENCRYPTION_KEY first (the same key the API uses)")
    done = {"notes": 0, "contact_messages": 0}
    with factory.begin() as s:
        for row in s.scalars(select(OrgObligation).where(OrgObligation.notes.is_not(None))):
            if not is_sealed(row.notes):
                row.notes = seal(row.notes)
                done["notes"] += 1
        for msg in s.scalars(select(ContactMessage)):
            if not is_sealed(msg.message):
                msg.message = seal(msg.message)  # type: ignore[assignment]
                done["contact_messages"] += 1
    return done
