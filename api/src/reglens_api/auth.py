"""Who is calling: the Next.js server vouches for the signed-in user with a signed token.

Browsers never talk to this API directly. The Next.js server (which runs Auth.js with
Google/GitHub sign-in) adds a short-lived token to each request:

    X-RegLens-User: <base64url(json payload)>.<base64url(HMAC-SHA256(secret, payload))>
    payload = {"sub": user id, "org": organisation id or null, "exp": unix time}
              or {"anon": true, "exp": ...} for a visitor who isn't signed in
              or {"sys": true, "exp": ...} for server-to-server calls (user sync)

The secret is INTERNAL_API_SECRET, shared by both servers and never sent to browsers.
Organisation access is checked against org_memberships on every request: a token naming an
organisation the user doesn't belong to is refused, so a stolen or edited token can't reach
another organisation's data (which row-level security also blocks).
"""

import base64
import hashlib
import hmac
import json
import time
from dataclasses import dataclass
from typing import Annotated
from uuid import UUID

from fastapi import Depends, Header, HTTPException
from sqlalchemy import select
from sqlalchemy.orm import Session

from reglens_core.config import settings
from reglens_core.db.models import OrgMembership

MAX_TOKEN_AGE_S = 300


def _b64(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).rstrip(b"=").decode()


def _unb64(text: str) -> bytes:
    return base64.urlsafe_b64decode(text + "=" * (-len(text) % 4))


def _secret() -> bytes | None:
    s = settings.internal_api_secret
    return s.get_secret_value().encode() if s and s.get_secret_value() else None


def sign(payload: dict[str, object], secret: bytes) -> str:
    body = _b64(json.dumps(payload, separators=(",", ":")).encode())
    mac = _b64(hmac.new(secret, body.encode(), hashlib.sha256).digest())
    return f"{body}.{mac}"


def verify(token: str, secret: bytes, now: float | None = None) -> dict[str, object]:
    try:
        body, mac = token.split(".", 1)
    except ValueError as exc:
        raise ValueError("malformed token") from exc
    expected = _b64(hmac.new(secret, body.encode(), hashlib.sha256).digest())
    if not hmac.compare_digest(mac, expected):
        raise ValueError("bad signature")
    payload = json.loads(_unb64(body))
    exp = float(payload.get("exp", 0))
    current = time.time() if now is None else now
    if exp < current or exp > current + MAX_TOKEN_AGE_S + 60:
        raise ValueError("expired or too long-lived token")
    return payload


@dataclass(frozen=True)
class Viewer:
    user_id: UUID
    org_id: UUID | None


def _payload(header: str | None) -> dict[str, object] | None:
    if not header:
        return None
    secret = _secret()
    if secret is None:
        raise HTTPException(503, "sign-in is not configured on the API (INTERNAL_API_SECRET)")
    try:
        return verify(header, secret)
    except (ValueError, json.JSONDecodeError) as exc:
        raise HTTPException(401, "invalid sign-in token") from exc


def optional_viewer(
    x_reglens_user: Annotated[str | None, Header()] = None,
) -> Viewer | None:
    payload = _payload(x_reglens_user)
    if payload is None or payload.get("sys") or "sub" not in payload:
        return None
    org = payload.get("org")
    return Viewer(UUID(str(payload["sub"])), UUID(str(org)) if org else None)


def require_signed(x_reglens_user: Annotated[str | None, Header()] = None) -> None:
    """With REQUIRE_SIGNED_REQUESTS, calls that spend LLM quota must come through the web app."""
    if settings.require_signed_requests and _payload(x_reglens_user) is None:
        raise HTTPException(401, "this API only answers requests from the RegLens web app")


def rate_key(x_reglens_user: Annotated[str | None, Header()] = None) -> tuple[str, bool]:
    """(who to count, signed in?) for rate limits. Signed-in people by account; anonymous
    visitors by `cl`, a salted hash the web server makes from their address (never the
    address itself); calls with neither share one bucket."""
    payload = _payload(x_reglens_user) or {}
    if payload.get("sub"):
        return f"u:{payload['sub']}", True
    cl = payload.get("cl")
    if isinstance(cl, str) and 8 <= len(cl) <= 64:
        return f"c:{cl}", False
    return "anon", False


def require_viewer(viewer: Annotated[Viewer | None, Depends(optional_viewer)]) -> Viewer:
    if viewer is None:
        raise HTTPException(401, "sign in first")
    return viewer


def require_system(x_reglens_user: Annotated[str | None, Header()] = None) -> None:
    payload = _payload(x_reglens_user)
    if not payload or not payload.get("sys"):
        raise HTTPException(403, "server-to-server endpoint")


def membership_role(s: Session, viewer: Viewer, org_id: UUID) -> str:
    """The viewer's role in org_id, or 403. Checked on every organisation request."""
    role = s.scalar(
        select(OrgMembership.role).where(
            OrgMembership.org_id == org_id, OrgMembership.user_id == viewer.user_id
        )
    )
    if role is None:
        raise HTTPException(403, "not a member of this organisation")
    return role
