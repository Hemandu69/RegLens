"""Users, organisations and each organisation's question history.

- POST /internal/users/sync  (server-to-server): called by Auth.js on sign-in. Creates the
  user on first sign-in, returns their memberships. Identity comes from Google/GitHub.
- GET  /me                    the signed-in user and their organisations
- POST /orgs                  create an organisation; the creator becomes its admin
- POST /orgs/join             join with an invite code (as member)
- GET  /orgs/{id}             organisation detail; members; invite code (admins only)
- PATCH /orgs/{id}            admins set the business types (they filter tracker and digest)
- POST /orgs/{id}/invite      admins rotate the invite code
- PUT  /me/digest             turn the weekly digest email on or off
- PUT  /me/signin-emails      turn the "new sign-in" email on or off
- POST /orgs/{id}/invites     admins invite a colleague by email (20 a day per organisation)

Account emails (welcome, new sign-in, organisation created, member joined, invitation) are
sent in the background after the response; see reglens_api.notify.
- GET  /orgs/{id}/history     the organisation's questions and answers (row-level security)
"""

import re
import secrets
from datetime import UTC, datetime, timedelta
from typing import Annotated, Any
from uuid import UUID

from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy import func, select
from sqlalchemy.orm import Session, sessionmaker

from reglens_api.auth import Viewer, membership_role, require_system, require_viewer
from reglens_api.notify import deliver, site
from reglens_api.routes_admin import admin_emails
from reglens_core import emails
from reglens_core.db.models import (
    Answer,
    Organisation,
    OrgInvite,
    OrgMembership,
    Question,
    User,
)
from reglens_core.db.session import org_session
from reglens_core.db.vocab import BusinessType, OrgRole

router = APIRouter()


class SyncIn(BaseModel):
    # Google/GitHub verify the address; this only rejects obvious garbage.
    email: str = Field(pattern=r"^[^@\s]+@[^@\s]+\.[^@\s]+$", max_length=254)
    name: str | None = None


class Membership(BaseModel):
    org_id: UUID
    name: str
    slug: str
    role: str


class MeOut(BaseModel):
    user_id: UUID
    email: str
    name: str | None
    digest: bool = True
    signin_emails: bool = True
    is_admin: bool = False  # may open /admin (ADMIN_EMAILS)
    organisations: list[Membership]


class DigestIn(BaseModel):
    enabled: bool


class InviteIn(BaseModel):
    email: str = Field(pattern=r"^[^@\s]+@[^@\s]+\.[^@\s]+$", max_length=254)


INVITES_PER_DAY = 20
SIGNIN_EMAIL_GAP = timedelta(hours=20)


class OrgPatch(BaseModel):
    business_types: list[BusinessType]


class OrgIn(BaseModel):
    name: str = Field(min_length=2, max_length=80)
    business_types: list[BusinessType] = Field(default_factory=list)


class JoinIn(BaseModel):
    invite_code: str = Field(min_length=6, max_length=64)


class MemberOut(BaseModel):
    user_id: UUID
    email: str
    name: str | None
    role: str


class OrgOut(BaseModel):
    org_id: UUID
    name: str
    slug: str
    business_types: list[str]
    role: str
    invite_code: str | None  # admins only
    members: list[MemberOut]


class HistoryItem(BaseModel):
    question_id: int
    asked_at: datetime
    query: str
    as_of: str
    business_type: str | None
    status: str | None
    claims: int
    provider: str | None


def _memberships(s: Session, user_id: UUID) -> list[Membership]:
    rows = s.execute(
        select(Organisation, OrgMembership.role)
        .join(OrgMembership, OrgMembership.org_id == Organisation.id)
        .where(OrgMembership.user_id == user_id)
        .order_by(Organisation.name)
    ).all()
    return [Membership(org_id=o.id, name=o.name, slug=o.slug, role=r) for o, r in rows]


def _slug(s: Session, name: str) -> str:
    base = re.sub(r"[^a-z0-9]+", "-", name.lower()).strip("-")[:40] or "org"
    slug, n = base, 1
    while s.scalar(select(Organisation.id).where(Organisation.slug == slug)):
        n += 1
        slug = f"{base}-{n}"
    return slug


def _org_out(s: Session, org: Organisation, role: str) -> OrgOut:
    members = s.execute(
        select(User, OrgMembership.role)
        .join(OrgMembership, OrgMembership.user_id == User.id)
        .where(OrgMembership.org_id == org.id)
        .order_by(User.email)
    ).all()
    return OrgOut(
        org_id=org.id,
        name=org.name,
        slug=org.slug,
        business_types=org.business_types,
        role=role,
        invite_code=org.invite_code if role == OrgRole.ADMIN.value else None,
        members=[MemberOut(user_id=u.id, email=u.email, name=u.name, role=r) for u, r in members],
    )


def build(get_factory) -> APIRouter:  # type: ignore[no-untyped-def]
    Factory = Annotated[sessionmaker[Session], Depends(get_factory)]  # noqa: N806
    ViewerDep = Annotated[Viewer, Depends(require_viewer)]  # noqa: N806

    @router.post(
        "/internal/users/sync", response_model=MeOut, dependencies=[Depends(require_system)]
    )
    def sync_user(body: SyncIn, factory: Factory, tasks: BackgroundTasks) -> MeOut:
        # Auth.js calls this once per sign-in (only then does it hand over the user).
        email = body.email.lower()
        now = datetime.now(UTC)
        with factory.begin() as s:
            user = s.scalar(select(User).where(func.lower(User.email) == email))
            if user is None:
                user = User(email=email, name=body.name, last_signin_email_at=now)
                s.add(user)
                s.flush()
                tasks.add_task(deliver, emails.welcome(user.email, user.name, site()))
            else:
                if body.name and not user.name:
                    user.name = body.name
                last = user.last_signin_email_at
                if user.signin_emails and (last is None or now - last >= SIGNIN_EMAIL_GAP):
                    user.last_signin_email_at = now
                    tasks.add_task(
                        deliver, emails.signin_notice(user.email, user.name, now, site())
                    )
            return MeOut(
                user_id=user.id,
                email=user.email,
                name=user.name,
                organisations=_memberships(s, user.id),
            )

    @router.get("/me", response_model=MeOut)
    def me(viewer: ViewerDep, factory: Factory) -> MeOut:
        with factory() as s:
            user = s.get(User, viewer.user_id)
            if user is None:
                raise HTTPException(401, "unknown user")
            return MeOut(
                user_id=user.id,
                email=user.email,
                name=user.name,
                digest=not user.digest_opt_out,
                signin_emails=user.signin_emails,
                is_admin=user.email.lower() in admin_emails(),
                organisations=_memberships(s, user.id),
            )

    @router.put("/me/signin-emails", response_model=MeOut)
    def set_signin_emails(body: DigestIn, viewer: ViewerDep, factory: Factory) -> MeOut:
        with factory.begin() as s:
            user = s.get(User, viewer.user_id)
            if user is None:
                raise HTTPException(401, "unknown user")
            user.signin_emails = body.enabled
        return me(viewer, factory)

    @router.put("/me/digest", response_model=MeOut)
    def set_digest(body: DigestIn, viewer: ViewerDep, factory: Factory) -> MeOut:
        with factory.begin() as s:
            user = s.get(User, viewer.user_id)
            if user is None:
                raise HTTPException(401, "unknown user")
            user.digest_opt_out = not body.enabled
        return me(viewer, factory)

    @router.patch("/orgs/{org_id}", response_model=OrgOut)
    def update_org(org_id: UUID, body: OrgPatch, viewer: ViewerDep, factory: Factory) -> OrgOut:
        with factory.begin() as s:
            if membership_role(s, viewer, org_id) != OrgRole.ADMIN.value:
                raise HTTPException(403, "only admins can change the business type")
            org = s.get_one(Organisation, org_id)
            org.business_types = sorted({b.value for b in body.business_types})
            s.flush()
            return _org_out(s, org, OrgRole.ADMIN.value)

    @router.post("/orgs", response_model=OrgOut, status_code=201)
    def create_org(
        body: OrgIn, viewer: ViewerDep, factory: Factory, tasks: BackgroundTasks
    ) -> OrgOut:
        with factory.begin() as s:
            org = Organisation(
                name=body.name.strip(),
                slug=_slug(s, body.name),
                business_types=[b.value for b in body.business_types],
                invite_code=secrets.token_urlsafe(12),
            )
            s.add(org)
            s.flush()
            s.add(OrgMembership(org_id=org.id, user_id=viewer.user_id, role=OrgRole.ADMIN.value))
            s.flush()
            admin = s.get_one(User, viewer.user_id)
            tasks.add_task(
                deliver, emails.org_created(admin.email, org.name, org.invite_code, site())
            )
            return _org_out(s, org, OrgRole.ADMIN.value)

    @router.post("/orgs/join", response_model=OrgOut)
    def join_org(
        body: JoinIn, viewer: ViewerDep, factory: Factory, tasks: BackgroundTasks
    ) -> OrgOut:
        with factory.begin() as s:
            org = s.scalar(select(Organisation).where(Organisation.invite_code == body.invite_code))
            if org is None:
                raise HTTPException(404, "no organisation has this invite code")
            existing = s.get(OrgMembership, (org.id, viewer.user_id))
            if existing is None:
                s.add(OrgMembership(org_id=org.id, user_id=viewer.user_id))
                s.flush()
                member = s.get_one(User, viewer.user_id)
                who = member.name or member.email
                tasks.add_task(deliver, emails.joined_member(member.email, org.name, site()))
                admins = s.scalars(
                    select(User.email)
                    .join(OrgMembership, OrgMembership.user_id == User.id)
                    .where(
                        OrgMembership.org_id == org.id,
                        OrgMembership.role == OrgRole.ADMIN.value,
                        User.id != member.id,
                    )
                ).all()
                for to in admins:
                    tasks.add_task(deliver, emails.joined_admin(to, org.name, who, site()))
            return _org_out(s, org, existing.role if existing else OrgRole.MEMBER.value)

    @router.get("/orgs/{org_id}", response_model=OrgOut)
    def get_org(org_id: UUID, viewer: ViewerDep, factory: Factory) -> OrgOut:
        with factory() as s:
            role = membership_role(s, viewer, org_id)
            return _org_out(s, s.get_one(Organisation, org_id), role)

    @router.post("/orgs/{org_id}/invites", status_code=202)
    def invite(
        org_id: UUID, body: InviteIn, viewer: ViewerDep, factory: Factory, tasks: BackgroundTasks
    ) -> dict[str, str]:
        to = body.email.strip().lower()
        with factory.begin() as s:
            if membership_role(s, viewer, org_id) != OrgRole.ADMIN.value:
                raise HTTPException(403, "only admins can invite people")
            org = s.get_one(Organisation, org_id)
            since = datetime.now(UTC) - timedelta(days=1)
            sent = s.scalar(
                select(func.count(OrgInvite.id)).where(
                    OrgInvite.org_id == org_id, OrgInvite.created_at >= since
                )
            )
            if (sent or 0) >= INVITES_PER_DAY:
                raise HTTPException(429, f"{INVITES_PER_DAY} invitations a day: try again tomorrow")
            if not org.invite_code:
                org.invite_code = secrets.token_urlsafe(12)
            inviter = s.get_one(User, viewer.user_id)
            s.add(OrgInvite(org_id=org_id, email=to, invited_by_id=viewer.user_id))
            tasks.add_task(
                deliver,
                emails.invitation(
                    to, org.name, inviter.name or inviter.email, org.invite_code, site()
                ),
            )
        return {"status": "sent", "email": to}

    @router.post("/orgs/{org_id}/invite", response_model=OrgOut)
    def rotate_invite(org_id: UUID, viewer: ViewerDep, factory: Factory) -> OrgOut:
        with factory.begin() as s:
            if membership_role(s, viewer, org_id) != OrgRole.ADMIN.value:
                raise HTTPException(403, "only admins can change the invite code")
            org = s.get_one(Organisation, org_id)
            org.invite_code = secrets.token_urlsafe(12)
            s.flush()
            return _org_out(s, org, OrgRole.ADMIN.value)

    @router.get("/orgs/{org_id}/history", response_model=list[HistoryItem])
    def org_history(
        org_id: UUID, viewer: ViewerDep, factory: Factory, limit: int = 50
    ) -> list[HistoryItem]:
        with factory() as s:
            membership_role(s, viewer, org_id)
        # Row-level security: this session can only see org_id's questions and answers.
        with org_session(factory, org_id) as s:
            rows = s.execute(
                select(Question, Answer)
                .outerjoin(Answer, Answer.question_id == Question.id)
                .order_by(Question.created_at.desc())
                .limit(min(max(limit, 1), 200))
            ).all()
            out = []
            for q, a in rows:
                data: dict[str, Any] = (a.answer or {}) if a else {}
                out.append(
                    HistoryItem(
                        question_id=q.id,
                        asked_at=q.created_at,
                        query=q.query,
                        as_of=q.as_of.isoformat(),
                        business_type=q.business_type,
                        status=data.get("status"),
                        claims=len(data.get("claims", [])),
                        provider=a.llm_provider if a else None,
                    )
                )
            return out

    return router
