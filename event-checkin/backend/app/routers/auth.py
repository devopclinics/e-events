from datetime import datetime, timedelta, timezone

import jwt
from fastapi import APIRouter, Depends, HTTPException, Request
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select

from ..database import get_db
from ..models import Event, User, Membership, EventUser, Organization
from ..schemas import UserOut
from ..auth import get_current_user, require_superadmin, require_verified_current_email, _org_role
from ..services.festiome_client import FestioMeClient, FestioMeUnavailable, get_festiome_client

router = APIRouter()


@router.post("/festiome-token")
async def festiome_token(
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
    client: FestioMeClient = Depends(get_festiome_client),
):
    """Exchange a Festio login and reconcile its event-group memberships."""
    from ..config import settings
    if not settings.festiome_internal_token:
        raise HTTPException(503, "FestioMe authentication is not configured")
    subject = user.firebase_uid or user.id

    # Event access is scoped per event. Owning an unrelated personal org must
    # not make this user a moderator here; explicit assignment maps to the
    # event role, while an owner/admin in this event's org maps to group admin.
    managed = (await db.execute(
        select(Event)
        .join(Membership, Membership.org_id == Event.org_id)
        .where(
            Membership.user_id == user.id,
            Membership.role.in_(["owner", "admin"]),
            Event.festiome_addon_enabled.is_(True),
            Event.festiome_enabled.is_(True),
        )
    )).scalars().all()
    assigned = (await db.execute(
        select(Event, EventUser)
        .join(EventUser, EventUser.event_id == Event.id)
        .where(
            EventUser.user_id == user.id,
            Event.festiome_addon_enabled.is_(True),
            Event.festiome_enabled.is_(True),
        )
    )).all()
    access: dict[str, tuple[Event, str]] = {event.id: (event, "admin") for event in managed}
    for event, event_user in assigned:
        if event.id not in access:
            if event_user.feature_permissions is not None and event_user.feature_permissions.get("festiome") not in ("view", "manage"):
                continue
            editable = (event_user.access_level or "edit") == "edit"
            moderate = event_user.feature_permissions.get("festiome") == "manage" if event_user.feature_permissions is not None else event_user.event_role == "manager"
            role = "moderator" if moderate and editable else "readonly" if event_user.feature_permissions is not None or not editable else "member"
            access[event.id] = (event, role)
    if access:
        if not client.configured:
            raise HTTPException(503, "FestioMe integration is not configured")
        try:
            for event, role in access.values():
                await client.upsert_user(
                    event.id,
                    subject=subject,
                    name=user.name,
                    email=user.email,
                    role=role,
                )
        except FestioMeUnavailable as exc:
            raise HTTPException(503, str(exc)) from exc
    now = datetime.now(timezone.utc)
    token = jwt.encode({
        "sub": subject,
        "email": user.email,
        "name": user.name,
        "iss": "guesthub",
        "aud": "festiome",
        "iat": now,
        "exp": now + timedelta(minutes=15),
    }, settings.festiome_internal_token, algorithm="HS256")
    return {"token": token, "expires_in": 900}


@router.post("/planner-token")
async def planner_token(
    event_id: str,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """Mint a short-lived scoped token for the standalone planner-service —
    same token-exchange pattern as /festiome-token. The frontend calls this
    once per planner session and then talks to planner-service directly."""
    from ..config import settings
    if not settings.planner_internal_token:
        raise HTTPException(503, "Planner is not configured")
    event = await db.get(Event, event_id)
    if not event:
        raise HTTPException(404, "Event not found")
    subject = user.firebase_uid or user.id
    role: str | None = None
    capabilities: list[str] = []
    if user.is_platform_superadmin:
        role = "admin"
    else:
        org_role = await _org_role(user, event.org_id, db)
        if org_role in ("owner", "admin"):
            role = "admin"
        else:
            eu = await db.scalar(select(EventUser).where(
                EventUser.event_id == event_id, EventUser.user_id == user.id
            ))
            if eu and org_role is not None:
                if eu.feature_permissions is not None:
                    level = eu.feature_permissions.get("planner")
                    if level in ("view", "manage"):
                        role = "member"
                        if level == "manage" and (eu.access_level or "edit") == "edit":
                            capabilities = ["tasks", "budget", "vendors", "documents", "runsheet"]
                elif eu.event_role == "manager":
                    role = "admin" if (eu.access_level or "edit") == "edit" else "member"
                elif eu.can_view_planner:
                    role = "member"
                    capabilities = [
                        name for allowed, name in (
                            (eu.can_manage_planner_tasks, "tasks"),
                            (eu.can_manage_planner_budget, "budget"),
                            (eu.can_manage_planner_vendors, "vendors"),
                            (eu.can_manage_planner_documents, "documents"),
                            (eu.can_manage_planner_runsheet, "runsheet"),
                        ) if allowed
                    ]
    if role is None:
        raise HTTPException(404, "Event not found")
    if role == "admin":
        capabilities = ["tasks", "budget", "vendors", "documents", "runsheet"]
    now = datetime.now(timezone.utc)
    token = jwt.encode({
        "sub": subject,
        "email": user.email,
        "name": user.name,
        "event_id": event.id,
        "org_id": event.org_id,
        "role": role,
        "capabilities": capabilities,
        "is_platform_superadmin": bool(user.is_platform_superadmin),
        "iss": "guesthub",
        "aud": "planner",
        "iat": now,
        "exp": now + timedelta(minutes=15),
    }, settings.planner_internal_token, algorithm="HS256")
    return {"token": token, "expires_in": 900}


@router.post("/live-token")
async def live_token(
    event_id: str,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """Mint a short-lived scoped staff token for Festio Live (engagement-
    service) — same token-exchange pattern as /planner-token. MVP role model:
    org owner/admin get role="admin" (full access); everyone else is denied
    for now. A capability-flag layer (Presenter/Moderator/Analyst, mirroring
    EventUser's planner capability booleans) is a real follow-up, not shipped
    in this pass — see the architecture doc's §I role table."""
    from ..config import settings
    if not settings.engagement_internal_token:
        raise HTTPException(503, "Festio Live is not configured")
    event = await db.get(Event, event_id)
    if not event:
        raise HTTPException(404, "Event not found")
    if not event.engagement_enabled:
        raise HTTPException(402, "Festio Live needs the Festio Live add-on. Buy it for this event to unlock it.", headers={"X-Required-Addon": "addon_engagement"})
    subject = user.firebase_uid or user.id
    role: str | None = None
    if user.is_platform_superadmin:
        role = "admin"
    else:
        org_role = await _org_role(user, event.org_id, db)
        if org_role in ("owner", "admin"):
            role = "admin"
        else:
            eu = await db.scalar(select(EventUser).where(EventUser.event_id == event_id, EventUser.user_id == user.id))
            if eu and org_role is not None and (eu.access_level or "edit") == "edit":
                if eu.feature_permissions is not None:
                    if eu.feature_permissions.get("live") == "manage": role = "admin"
                elif eu.event_role == "manager": role = "admin"
    if role is None:
        raise HTTPException(403, "You don't have access to Festio Live for this event")
    now = datetime.now(timezone.utc)
    token = jwt.encode({
        "sub": subject,
        "email": user.email,
        "name": user.name,
        "event_id": event.id,
        "org_id": event.org_id,
        "role": role,
        "capabilities": [],
        "identity_kind": "staff",
        "iss": "guesthub",
        "aud": "engagement",
        "iat": now,
        "exp": now + timedelta(minutes=15),
    }, settings.engagement_internal_token, algorithm="HS256")
    return {"token": token, "expires_in": 900}


@router.post("/marketing-token")
async def marketing_token(user: User = Depends(require_verified_current_email)):
    """Mint identity-only access for the isolated Marketing service.

    Marketing owns staff grants and performs the final authorization check.
    Reusing the internal service secret avoids introducing another operational
    secret while the JWT audience prevents a planner token being replayed.
    """
    from ..config import settings
    if not settings.planner_internal_token:
        raise HTTPException(503, "Marketing is not configured")
    timestamp = datetime.now(timezone.utc)
    token = jwt.encode({
        "sub": user.firebase_uid or user.id,
        "email": user.email,
        "name": user.name,
        "is_platform_superadmin": bool(user.is_platform_superadmin),
        "iss": "guesthub",
        "aud": "marketing",
        "email_verified": True,
        "iat": timestamp,
        "exp": timestamp + timedelta(minutes=15),
    }, settings.planner_internal_token, algorithm="HS256")
    return {"token": token, "expires_in": 900}


@router.get("/marketing-preferences")
async def get_marketing_preferences(user: User = Depends(require_verified_current_email)):
    from ..services.marketing_client import marketing_preferences
    try:
        return await marketing_preferences(user.email)
    except Exception:
        raise HTTPException(503, "Communication preferences are temporarily unavailable")


@router.put("/marketing-preferences")
async def save_marketing_preferences(body: dict, user: User = Depends(require_verified_current_email)):
    from ..services.marketing_client import marketing_preferences
    try:
        return await marketing_preferences(user.email, body)
    except Exception:
        raise HTTPException(503, "Communication preferences could not be saved")


@router.post("/ticketing-token")
async def ticketing_token(
    event_id: str,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """Mint a short-lived, event-scoped admin token for ticketing-service."""
    from ..config import settings
    if not settings.ticketing_internal_token:
        raise HTTPException(503, "Ticketing is not configured")
    event = await db.get(Event, event_id)
    if not event:
        raise HTTPException(404, "Event not found")
    role = "admin" if user.is_platform_superadmin else await _org_role(user, event.org_id, db)
    if role not in ("owner", "admin"):
        eu = await db.scalar(select(EventUser).where(EventUser.event_id == event_id, EventUser.user_id == user.id))
        if role is None or not eu or (eu.access_level or "edit") != "edit" or not eu.feature_permissions or eu.feature_permissions.get("ticketing") != "manage":
            raise HTTPException(404, "Event not found")
        role = "admin"
    org = await db.get(Organization, event.org_id)
    now = datetime.now(timezone.utc)
    token = jwt.encode({
        "sub": user.firebase_uid or user.id,
        "email": user.email,
        "name": user.name,
        "event_id": event.id,
        "org_id": event.org_id,
        "role": role,
        "iss": "guesthub",
        "aud": "ticketing",
        "currency": org.currency if org else "USD",
        "iat": now,
        "exp": now + timedelta(minutes=15),
    }, settings.ticketing_internal_token, algorithm="HS256")
    return {"token": token, "expires_in": 900}


@router.get("/me", response_model=UserOut)
async def me(request: Request, user: User = Depends(get_current_user), db: AsyncSession = Depends(get_db), junior_event_id: str | None = None):
    # Explicit JP workspace context only; ordinary profile reads never queue mail.
    if junior_event_id and getattr(request.state,'verified_email_identity',None)==(user.id,user.email.lower()):
        from ..services.junior_team import queue_first_signin_welcome
        await queue_first_signin_welcome(junior_event_id,user,db)
    # Effective role reflects org membership: a user is an org admin whenever
    # they are owner/admin of ANY org, regardless of whether that org has an
    # event yet. This used to also require the org to already have an event,
    # on the theory that staff members auto-get an empty personal org on
    # registration and shouldn't be treated as admins on it — but the actual
    # staff-invite flow (routers/events.py invite_org_member) never creates
    # that membership; it adds the invitee directly to the host org's real
    # membership list. So the event-join was gating a scenario that can't
    # happen, while blocking every brand-new organizer from ever reaching
    # /setup (ProtectedRoute's setupOnly requires role in admin/event_manager)
    # until after they'd already created their first event some other way —
    # a chicken-and-egg lockout. See auth.py's get_current_user for the one
    # place a personal org + owner Membership is actually provisioned.
    owned_org_id = await db.scalar(
        select(Membership.org_id)
        .where(
            Membership.user_id == user.id,
            Membership.role.in_(["owner", "admin"]),
        )
        .order_by(Membership.created_at)
        .limit(1)
    )
    is_org_admin = owned_org_id is not None
    is_event_manager = bool(await db.scalar(
        select(EventUser.id).where(
            EventUser.user_id == user.id,
            EventUser.event_role == "manager",
        ).limit(1)
    ))
    effective_admin = is_org_admin or user.is_platform_superadmin
    role = "admin" if effective_admin else "event_manager" if is_event_manager else "official"
    redesign_cohort = "legacy_only"
    if owned_org_id:
        redesign_cohort = await db.scalar(
            select(Organization.redesign_cohort).where(Organization.id == owned_org_id)
        ) or "legacy_only"
    return UserOut(
        id=user.id, name=user.name, email=user.email,
        role=role,
        created_at=user.created_at,
        is_support_agent=user.is_support_agent,
        is_platform_superadmin=user.is_platform_superadmin,
        is_org_admin=is_org_admin,
        redesign_cohort=redesign_cohort,
    )


@router.get("/google-status")
async def google_status():
    # Google is now handled by Firebase — always available when Firebase is configured
    from ..config import settings
    return {"enabled": bool(settings.firebase_credentials)}


@router.get("/users", response_model=list[UserOut])
async def list_users(_: User = Depends(require_superadmin), db: AsyncSession = Depends(get_db)):
    result = await db.execute(select(User).order_by(User.created_at.desc()))
    return result.scalars().all()


@router.put("/users/{user_id}/role")
async def update_role(
    user_id: str,
    role: str,
    _: User = Depends(require_superadmin),
    db: AsyncSession = Depends(get_db),
):
    if role not in ("admin", "official"):
        raise HTTPException(400, "Role must be admin or official")
    user = await db.get(User, user_id)
    if not user:
        raise HTTPException(404, "User not found")
    user.role = role
    await db.commit()
    return {"ok": True}

# Verification is available before the user's email can authorize DB account linking.
from .auth_verification import router as verification_router
router.include_router(verification_router)

from .auth_password_reset import router as password_reset_router
router.include_router(password_reset_router)
