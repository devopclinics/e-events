"""Venue Access Intelligence add-on — zones, ticket types, and scan analytics.

This module is self-contained and OFF by default (`Event.venue_access_enabled`).
It NEVER touches the legacy check-in flow (`scanner.scan_qr`). The new zone-scan
endpoint lives in scanner.py and reuses the helpers here.
"""
from ..services.guest_identity import guest_token_matches
import json
from collections import defaultdict
from datetime import datetime, timedelta

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import select, func
from sqlalchemy.ext.asyncio import AsyncSession

from ..database import get_db
from ..models import Event, Guest, Zone, TicketType, ScanEvent, User
from ..schemas import (
    ZoneCreate, ZoneUpdate, ZoneOut,
    TicketTypeCreate, TicketTypeUpdate, TicketTypeOut,
    GuestTicketAssign, PeakBucket, FlowEdge, JourneyStep, GuardianAuthorizationUpdate,
)
from ..auth import require_paid_event_admin, require_paid_event_member

router = APIRouter()


# ── shared helpers (also used by the zone-scan endpoint in scanner.py) ────────

async def access_event(event_id: str, db: AsyncSession) -> Event:
    ev = await db.get(Event, event_id)
    if not ev:
        raise HTTPException(404, "Event not found")
    if not ev.venue_access_enabled:
        raise HTTPException(400, "Venue access is not enabled for this event")
    return ev


async def zone_occupancy(zone_id: str, db: AsyncSession) -> int:
    """Count guests whose latest accepted movement in this zone is an entry."""
    rows = (await db.execute(
        select(ScanEvent.guest_id, ScanEvent.direction)
        .where(ScanEvent.zone_id == zone_id, ScanEvent.denied.is_(False))
        .order_by(ScanEvent.guest_id, ScanEvent.scanned_at.desc(), ScanEvent.id.desc())
    )).all()
    latest: dict[str, str] = {}
    for guest_id, direction in rows:
        latest.setdefault(guest_id, direction)
    return sum(direction == "in" for direction in latest.values())


# Sources that count as already-trusted without a guardian confirm step:
# None/absent = legacy or admin-authored (access.py's own PUT below), "admin" =
# same, "rsvp_submitter" = the RSVP submitter auto-authorizing themself for
# their own invitee. Everything else ("rsvp_other", "guardian_hub_other") was
# designated by someone other than the guardian themself and needs an explicit
# confirm via the guardian's own /r/{invite_token} link before it's usable.
_TRUSTED_GUARDIAN_SOURCES = (None, "admin", "rsvp_submitter")


def _entry_is_usable(entry: dict) -> bool:
    return entry.get("source") in _TRUSTED_GUARDIAN_SOURCES or bool(entry.get("confirmed_at"))


async def usable_guardian_candidates(
    event: Event, child_guest: Guest, db: AsyncSession,
) -> list[dict[str, str]]:
    """Return only confirmed/trusted guardian names for this junior.

    This staff-only response deliberately contains no QR credentials and is
    scoped to the child currently being scanned. It helps staff identify who
    should present a pass without exposing the event guest list.
    """
    if not event.junior_guardian_handoff_enabled:
        return []
    entries = (event.guardian_authorizations or {}).get(child_guest.id) or []
    usable_ids = [
        entry.get("guardian_guest_id") for entry in entries
        if entry.get("guardian_guest_id") and _entry_is_usable(entry)
    ]
    if not usable_ids:
        return []
    guardians = (await db.execute(
        select(Guest).where(Guest.event_id == event.id, Guest.id.in_(usable_ids))
    )).scalars().all()
    from ..services.event_forms import is_junior
    by_id = {guardian.id: guardian for guardian in guardians if guardian.id != child_guest.id and not is_junior(event, guardian)}
    return [
        {
            "guardian_guest_id": guardian.id,
            "name": " ".join(part for part in (guardian.first_name, guardian.last_name) if part).strip(),
            "relationship": entry.get("relationship") or "Authorized guardian",
        }
        for entry in entries
        if entry.get("guardian_guest_id") in by_id and _entry_is_usable(entry)
        for guardian in [by_id[entry["guardian_guest_id"]]]
    ]


async def verify_guardian_handoff(
    event: Event, child_guest: Guest, guardian_token: str | None, db: AsyncSession,
    guardian_guest_id: str | None = None,
) -> tuple[Guest | None, str | None, str | None]:
    """Check whether the QR token or staff-selected ID is a usable, authorized guardian
    for `child_guest`. Callers must authenticate and authorize the scanner
    operator before accepting a staff-selected ID. The selected ID records
    staff identity verification, never QR verification.
    Returns (guardian, relationship, denial_reason).

    (None, None, None) is a pure no-op: the event doesn't use this feature, or
    this guest has no configured entries at all — every guest/event not using
    guardian handoff takes this path, unchanged from before this helper
    existed. Only guests WITH configured entries can ever be denied."""
    if not event.junior_guardian_handoff_enabled:
        return None, None, None
    entries = (event.guardian_authorizations or {}).get(child_guest.id) or []
    if not entries:
        return None, None, None
    token = (guardian_token or "").strip()
    selected_id = (guardian_guest_id or "").strip()
    if selected_id and token:
        return None, None, "Choose either staff guardian verification or a guardian QR pass"
    if selected_id and not event.manual_checkin_enabled:
        return None, None, "Manual guardian verification is not enabled for this event"
    guardian = (
        await db.scalar(select(Guest).where(
            Guest.event_id == event.id,
            Guest.id == selected_id if selected_id else guest_token_matches("qr_token", token),
        )) if selected_id or token else None
    )
    match = next((entry for entry in entries if guardian and entry.get("guardian_guest_id") == guardian.id), None)
    if not token and not selected_id:
        return None, None, "Authorized guardian credential is required"
    from ..services.event_forms import is_junior
    if not guardian or not match or guardian.id == child_guest.id or is_junior(event, guardian):
        return None, None, "An authorized adult guardian is required for this junior"
    if not _entry_is_usable(match):
        return None, None, "Guardian authorization is awaiting confirmation from the guardian"
    return guardian, match.get("relationship") or "Authorized guardian", None


def _zones_of_ticket(tt: TicketType | None) -> set[str] | None:
    """Allowed zone ids for a ticket type. None = all zones allowed."""
    if not tt or not tt.allowed_zone_ids:
        return None
    try:
        vals = json.loads(tt.allowed_zone_ids)
        return set(vals) if vals else None
    except Exception:
        return None


async def ticket_allows(guest: Guest, zone_id: str, db: AsyncSession) -> tuple[bool, str | None]:
    """(allowed, reason). A guest with no ticket type is unrestricted."""
    if not guest.ticket_type_id:
        return True, None
    tt = await db.get(TicketType, guest.ticket_type_id)
    allowed = _zones_of_ticket(tt)
    if allowed is None or zone_id in allowed:
        return True, None
    return False, f"{tt.name if tt else 'This'} ticket is not valid for this zone"


def _zone_list(raw: str | None) -> list[str] | None:
    if not raw:
        return None
    try:
        return json.loads(raw)
    except Exception:
        return None


async def _zone_out(z: Zone, db: AsyncSession) -> ZoneOut:
    return ZoneOut(
        id=z.id, event_id=z.event_id, name=z.name, description=z.description,
        capacity=z.capacity, direction_mode=z.direction_mode, sort_order=z.sort_order,
        is_active=z.is_active, occupancy=await zone_occupancy(z.id, db),
    )


async def _get_zone(event_id: str, zone_id: str, db: AsyncSession) -> Zone:
    z = await db.get(Zone, zone_id)
    if not z or z.event_id != event_id:
        raise HTTPException(404, "Zone not found")
    return z


# ── Zones CRUD ────────────────────────────────────────────────────────────────

@router.get("/{event_id}/zones", response_model=list[ZoneOut])
async def list_zones(event_id: str, db: AsyncSession = Depends(get_db),
                     _: User = Depends(require_paid_event_member)):
    await access_event(event_id, db)
    rows = (await db.execute(select(Zone).where(Zone.event_id == event_id)
                             .order_by(Zone.sort_order, Zone.created_at))).scalars().all()
    return [await _zone_out(z, db) for z in rows]


@router.post("/{event_id}/zones", response_model=ZoneOut, status_code=201)
async def create_zone(event_id: str, data: ZoneCreate, db: AsyncSession = Depends(get_db),
                      _: User = Depends(require_paid_event_admin)):
    await access_event(event_id, db)
    z = Zone(event_id=event_id, name=data.name, description=data.description,
             capacity=data.capacity, direction_mode=data.direction_mode, sort_order=data.sort_order)
    db.add(z)
    await db.commit()
    await db.refresh(z)
    return await _zone_out(z, db)


@router.put("/{event_id}/zones/{zone_id}", response_model=ZoneOut)
async def update_zone(event_id: str, zone_id: str, data: ZoneUpdate,
                      db: AsyncSession = Depends(get_db), _: User = Depends(require_paid_event_admin)):
    await access_event(event_id, db)
    z = await _get_zone(event_id, zone_id, db)
    for k, v in data.model_dump(exclude_unset=True).items():
        setattr(z, k, v)
    await db.commit()
    await db.refresh(z)
    return await _zone_out(z, db)


@router.delete("/{event_id}/zones/{zone_id}", status_code=204)
async def delete_zone(event_id: str, zone_id: str, db: AsyncSession = Depends(get_db),
                      _: User = Depends(require_paid_event_admin)):
    await access_event(event_id, db)
    z = await _get_zone(event_id, zone_id, db)
    await db.delete(z)
    await db.commit()


# ── Ticket types CRUD ─────────────────────────────────────────────────────────

async def _tt_out(tt: TicketType, db: AsyncSession) -> TicketTypeOut:
    count = await db.scalar(select(func.count(Guest.id)).where(Guest.ticket_type_id == tt.id)) or 0
    return TicketTypeOut(
        id=tt.id, event_id=tt.event_id, name=tt.name, color=tt.color, description=tt.description,
        capacity=tt.capacity, allowed_zone_ids=_zone_list(tt.allowed_zone_ids),
        sort_order=tt.sort_order, is_active=tt.is_active, assigned_count=int(count),
    )


@router.get("/{event_id}/ticket-types", response_model=list[TicketTypeOut])
async def list_ticket_types(event_id: str, db: AsyncSession = Depends(get_db),
                            _: User = Depends(require_paid_event_member)):
    await access_event(event_id, db)
    rows = (await db.execute(select(TicketType).where(TicketType.event_id == event_id)
                             .order_by(TicketType.sort_order, TicketType.created_at))).scalars().all()
    return [await _tt_out(t, db) for t in rows]


@router.post("/{event_id}/ticket-types", response_model=TicketTypeOut, status_code=201)
async def create_ticket_type(event_id: str, data: TicketTypeCreate, db: AsyncSession = Depends(get_db),
                             _: User = Depends(require_paid_event_admin)):
    await access_event(event_id, db)
    tt = TicketType(
        event_id=event_id, name=data.name, color=data.color, description=data.description,
        capacity=data.capacity,
        allowed_zone_ids=json.dumps(data.allowed_zone_ids) if data.allowed_zone_ids else None,
        sort_order=data.sort_order,
    )
    db.add(tt)
    await db.commit()
    await db.refresh(tt)
    return await _tt_out(tt, db)


@router.put("/{event_id}/ticket-types/{tt_id}", response_model=TicketTypeOut)
async def update_ticket_type(event_id: str, tt_id: str, data: TicketTypeUpdate,
                             db: AsyncSession = Depends(get_db), _: User = Depends(require_paid_event_admin)):
    await access_event(event_id, db)
    tt = await db.get(TicketType, tt_id)
    if not tt or tt.event_id != event_id:
        raise HTTPException(404, "Ticket type not found")
    fields = data.model_dump(exclude_unset=True)
    if "allowed_zone_ids" in fields:
        tt.allowed_zone_ids = json.dumps(fields.pop("allowed_zone_ids")) if fields.get("allowed_zone_ids") else None
        fields.pop("allowed_zone_ids", None)
    for k, v in fields.items():
        setattr(tt, k, v)
    await db.commit()
    await db.refresh(tt)
    return await _tt_out(tt, db)


@router.delete("/{event_id}/ticket-types/{tt_id}", status_code=204)
async def delete_ticket_type(event_id: str, tt_id: str, db: AsyncSession = Depends(get_db),
                             _: User = Depends(require_paid_event_admin)):
    await access_event(event_id, db)
    tt = await db.get(TicketType, tt_id)
    if not tt or tt.event_id != event_id:
        raise HTTPException(404, "Ticket type not found")
    # Unassign from guests first (FK is nullable, no cascade).
    guests = (await db.execute(select(Guest).where(Guest.ticket_type_id == tt_id))).scalars().all()
    for g in guests:
        g.ticket_type_id = None
    await db.delete(tt)
    await db.commit()


@router.put("/{event_id}/guests/{gid}/ticket-type", response_model=TicketTypeOut | None)
async def assign_ticket_type(event_id: str, gid: str, data: GuestTicketAssign,
                             db: AsyncSession = Depends(get_db), _: User = Depends(require_paid_event_admin)):
    await access_event(event_id, db)
    g = await db.get(Guest, gid)
    if not g or g.event_id != event_id:
        raise HTTPException(404, "Guest not found")
    if data.ticket_type_id:
        tt = await db.get(TicketType, data.ticket_type_id)
        if not tt or tt.event_id != event_id:
            raise HTTPException(404, "Ticket type not found")
        # Capacity: a ticket class holds at most `capacity` guests. Only checked
        # when newly assigning this ticket (re-saving the same one is a no-op).
        if tt.capacity is not None and g.ticket_type_id != tt.id:
            held = await db.scalar(
                select(func.count(Guest.id)).where(
                    Guest.ticket_type_id == tt.id, Guest.id != gid
                )
            ) or 0
            if held >= tt.capacity:
                raise HTTPException(409, f"{tt.name} is sold out (capacity {tt.capacity}).")
    g.ticket_type_id = data.ticket_type_id
    await db.commit()
    if not g.ticket_type_id:
        return None
    tt = await db.get(TicketType, g.ticket_type_id)
    return await _tt_out(tt, db)


# ── Analytics ─────────────────────────────────────────────────────────────────

@router.get("/{event_id}/access/occupancy")
async def occupancy(event_id: str, db: AsyncSession = Depends(get_db),
                    _: User = Depends(require_paid_event_member)):
    await access_event(event_id, db)
    zones = (await db.execute(select(Zone).where(Zone.event_id == event_id, Zone.is_active.is_(True))
                              .order_by(Zone.sort_order))).scalars().all()
    out = []
    total = 0
    for z in zones:
        occ = await zone_occupancy(z.id, db)
        total += occ
        out.append({"id": z.id, "name": z.name, "occupancy": occ, "capacity": z.capacity})
    return {"zones": out, "total_inside": total}


@router.get("/{event_id}/access/peak", response_model=list[PeakBucket])
async def peak(event_id: str, bucket_minutes: int = 15, db: AsyncSession = Depends(get_db),
               _: User = Depends(require_paid_event_member)):
    await access_event(event_id, db)
    bucket_minutes = max(1, min(bucket_minutes, 240))
    rows = (await db.execute(
        select(ScanEvent.scanned_at, ScanEvent.direction)
        .where(ScanEvent.event_id == event_id, ScanEvent.denied.is_(False))
        .order_by(ScanEvent.scanned_at)
    )).all()
    buckets: dict[datetime, list[int]] = defaultdict(lambda: [0, 0])
    for ts, direction in rows:
        if not ts:
            continue
        floored = ts - timedelta(minutes=ts.minute % bucket_minutes, seconds=ts.second, microseconds=ts.microsecond)
        idx = 0 if direction == "in" else 1
        buckets[floored][idx] += 1
    return [PeakBucket(t=k.isoformat(), ins=v[0], outs=v[1]) for k, v in sorted(buckets.items())]


@router.get("/{event_id}/access/flow", response_model=list[FlowEdge])
async def flow(event_id: str, db: AsyncSession = Depends(get_db),
               _: User = Depends(require_paid_event_member)):
    await access_event(event_id, db)
    rows = (await db.execute(
        select(ScanEvent.guest_id, ScanEvent.zone_id, ScanEvent.scanned_at)
        .where(ScanEvent.event_id == event_id, ScanEvent.direction == "in", ScanEvent.denied.is_(False))
        .order_by(ScanEvent.guest_id, ScanEvent.scanned_at)
    )).all()
    names = {z.id: z.name for z in (await db.execute(
        select(Zone).where(Zone.event_id == event_id))).scalars().all()}
    edges: dict[tuple, int] = defaultdict(int)
    seqs: dict[str, list[str]] = defaultdict(list)
    for gid, zid, _ts in rows:
        seqs[gid].append(zid)
    for gid, zs in seqs.items():
        prev = None
        for zid in zs:
            edges[(prev, zid)] += 1
            prev = zid
    out = []
    for (frm, to), cnt in sorted(edges.items(), key=lambda kv: -kv[1]):
        out.append(FlowEdge(from_zone=names.get(frm) if frm else None, to_zone=names.get(to, "?"), count=cnt))
    return out


@router.get("/{event_id}/guests/{gid}/journey", response_model=list[JourneyStep])
async def journey(event_id: str, gid: str, db: AsyncSession = Depends(get_db),
                  _: User = Depends(require_paid_event_member)):
    await access_event(event_id, db)
    rows = (await db.execute(
        select(ScanEvent).where(ScanEvent.event_id == event_id, ScanEvent.guest_id == gid)
        .order_by(ScanEvent.scanned_at)
    )).scalars().all()
    names = {z.id: z.name for z in (await db.execute(
        select(Zone).where(Zone.event_id == event_id))).scalars().all()}
    actor_ids = {s.scanned_by for s in rows if s.scanned_by}
    guardian_ids = {s.guardian_guest_id for s in rows if s.guardian_guest_id}
    actors = {}
    if actor_ids:
        actors = {u.id: u for u in (await db.execute(
            select(User).where(User.id.in_(actor_ids))
        )).scalars().all()}
    guardians = {}
    if guardian_ids:
        guardians = {g.id: g for g in (await db.execute(
            select(Guest).where(Guest.id.in_(guardian_ids))
        )).scalars().all()}
    return [
        JourneyStep(zone_name=names.get(s.zone_id), direction=s.direction,
                    scanned_at=s.scanned_at, denied=s.denied, deny_reason=s.deny_reason,
                    scanned_by_user_id=s.scanned_by,
                    scanned_by_name=actors[s.scanned_by].name if s.scanned_by in actors else None,
                    scanned_by_email=actors[s.scanned_by].email if s.scanned_by in actors else None,
                    guardian_guest_id=s.guardian_guest_id,
                    guardian_name=((f"{guardians[s.guardian_guest_id].first_name or ''} {guardians[s.guardian_guest_id].last_name or ''}").strip()
                                   if s.guardian_guest_id in guardians else None),
                    guardian_relationship=s.guardian_relationship,
                    guardian_verification_method=s.guardian_verification_method)
        for s in rows
    ]


def _guardian_guest_name(guest: Guest) -> str:
    return f"{guest.first_name or ''} {guest.last_name or ''}".strip() or guest.email or guest.phone or "Unnamed guest"


@router.get("/{event_id}/access/guardian-authorizations")
async def get_guardian_authorizations(event_id: str, db: AsyncSession = Depends(get_db),
                                      _: User = Depends(require_paid_event_admin)):
    event = await access_event(event_id, db)
    guests = (await db.execute(select(Guest).where(Guest.event_id == event_id)
                               .order_by(Guest.first_name, Guest.last_name))).scalars().all()
    by_id = {guest.id: guest for guest in guests}
    rows = []
    for child_id, entries in (event.guardian_authorizations or {}).items():
        child = by_id.get(child_id)
        if not child:
            continue
        for entry in entries or []:
            guardian = by_id.get(entry.get("guardian_guest_id"))
            if guardian:
                source, confirmed_at = entry.get("source"), entry.get("confirmed_at")
                status = "pending" if not _entry_is_usable(entry) else ("confirmed" if source else "admin")
                rows.append({"child_guest_id": child.id, "child_name": _guardian_guest_name(child),
                             "guardian_guest_id": guardian.id, "guardian_name": _guardian_guest_name(guardian),
                             "relationship": entry.get("relationship") or "Authorized guardian",
                             # Echoed back verbatim on save so re-saving this panel can never
                             # silently un-confirm a pending RSVP/GuestHub-designated guardian.
                             "source": source, "confirmed_at": confirmed_at, "status": status})
    return {"enabled": bool(event.junior_guardian_handoff_enabled), "authorizations": rows,
            "designation_scope": event.guardian_designation_scope or "party"}


@router.put("/{event_id}/access/guardian-authorizations")
async def update_guardian_authorizations(event_id: str, body: GuardianAuthorizationUpdate,
                                         db: AsyncSession = Depends(get_db),
                                         user: User = Depends(require_paid_event_admin)):
    event = await access_event(event_id, db)
    guest_ids = set((await db.execute(select(Guest.id).where(Guest.event_id == event_id))).scalars().all())
    normalized: dict[str, list[dict]] = defaultdict(list)
    seen: set[tuple[str, str]] = set()
    for entry in body.authorizations:
        if entry.child_guest_id not in guest_ids or entry.guardian_guest_id not in guest_ids:
            raise HTTPException(400, "Child and guardian must belong to this event")
        if entry.child_guest_id == entry.guardian_guest_id:
            raise HTTPException(400, "A junior cannot be their own guardian")
        key = (entry.child_guest_id, entry.guardian_guest_id)
        if key in seen:
            continue
        seen.add(key)
        new_entry = {"guardian_guest_id": entry.guardian_guest_id,
                     "relationship": entry.relationship.strip() or "Authorized guardian"}
        # Preserve source/confirmed_at when the frontend echoes them back for a
        # row it loaded from GET — only a genuinely new admin-added row (which
        # never had them) stays in the legacy 2-key shape.
        if entry.source is not None:
            new_entry["source"] = entry.source
        if entry.confirmed_at is not None:
            new_entry["confirmed_at"] = entry.confirmed_at
        normalized[entry.child_guest_id].append(new_entry)
    event.junior_guardian_handoff_enabled = body.enabled
    event.guardian_authorizations = dict(normalized)
    event.guardian_designation_scope = body.designation_scope
    from ..services.marketing_client import capture_event_outcome
    await capture_event_outcome(db,event,"configured",event.id)
    await db.commit()
    return await get_guardian_authorizations(event_id, db, user)


@router.get("/{event_id}/access/movements")
async def access_movements(event_id: str, limit: int = 1000, db: AsyncSession = Depends(get_db),
                           _: User = Depends(require_paid_event_member)):
    await access_event(event_id, db)
    limit = max(1, min(limit, 5000))
    rows = (await db.execute(select(ScanEvent).where(ScanEvent.event_id == event_id)
                             .order_by(ScanEvent.scanned_at.desc(), ScanEvent.id.desc()).limit(limit))).scalars().all()
    guest_ids = {value for row in rows for value in (row.guest_id, row.guardian_guest_id) if value}
    zone_ids = {row.zone_id for row in rows if row.zone_id}
    user_ids = {row.scanned_by for row in rows if row.scanned_by}
    guests = {g.id: g for g in (await db.execute(select(Guest).where(Guest.id.in_(guest_ids)))).scalars().all()} if guest_ids else {}
    zones = {z.id: z for z in (await db.execute(select(Zone).where(Zone.id.in_(zone_ids)))).scalars().all()} if zone_ids else {}
    users = {u.id: u for u in (await db.execute(select(User).where(User.id.in_(user_ids)))).scalars().all()} if user_ids else {}
    return [{"id": row.id, "guest_id": row.guest_id,
             "guest_name": _guardian_guest_name(guests[row.guest_id]) if row.guest_id in guests else "Unknown guest",
             "zone_name": zones[row.zone_id].name if row.zone_id in zones else None,
             "direction": row.direction, "scanned_at": row.scanned_at,
             "denied": row.denied, "deny_reason": row.deny_reason,
             "guardian_guest_id": row.guardian_guest_id,
             "guardian_name": _guardian_guest_name(guests[row.guardian_guest_id]) if row.guardian_guest_id in guests else None,
             "guardian_relationship": row.guardian_relationship,
             "guardian_verification_method": row.guardian_verification_method,
             "scanned_by_name": users[row.scanned_by].name if row.scanned_by in users else None}
            for row in rows]


# Explicit per-session access. Unassigned guests fail closed on restricted sessions.
from pydantic import BaseModel, Field
from typing import Literal
from ..models import GuestSessionAccess
from ..services.session_access import restricted_sessions, session_seating_mode

class SessionDecisionUpdate(BaseModel):
    guest_ids: list[str] = Field(min_length=1, max_length=500)
    decision: Literal['allow', 'block', 'review']

class SessionRestrictionUpdate(BaseModel):
    restricted: bool

@router.get('/{event_id}/session-access')
async def session_access_list(event_id: str, db: AsyncSession = Depends(get_db), user: User = Depends(require_paid_event_admin)):
    event = await access_event(event_id, db)
    zones = (await db.scalars(select(Zone).where(Zone.event_id == event_id, Zone.is_active.is_(True)).order_by(Zone.sort_order))).all()
    guests = (await db.scalars(select(Guest).where(Guest.event_id == event_id).order_by(Guest.first_name, Guest.last_name))).all()
    rows = (await db.scalars(select(GuestSessionAccess).where(GuestSessionAccess.event_id == event_id))).all()
    return dict(zones=[dict(id=z.id, name=z.name, restricted=z.id in restricted_sessions(event), seating_mode=session_seating_mode(event,z.id)) for z in zones], guests=[dict(id=g.id, name=(g.first_name+' '+g.last_name).strip(), email=g.email, phone=g.phone) for g in guests], decisions=[dict(guest_id=r.guest_id, zone_id=r.zone_id, decision=r.decision, updated_at=r.updated_at, updated_by=r.updated_by) for r in rows])

@router.put('/{event_id}/session-access/{zone_id}/restriction')
async def session_access_restriction(event_id: str, zone_id: str, data: SessionRestrictionUpdate, db: AsyncSession = Depends(get_db), user: User = Depends(require_paid_event_admin)):
    await access_event(event_id, db)
    await _get_zone(event_id, zone_id, db)
    event = await db.scalar(select(Event).where(Event.id == event_id).with_for_update())
    ids = set(restricted_sessions(event))
    if data.restricted: ids.add(zone_id)
    else: ids.discard(zone_id)
    event.setup_preferences = {**(event.setup_preferences or {}), 'restricted_session_ids': sorted(ids)}
    await db.commit()
    return dict(restricted=data.restricted)

@router.put('/{event_id}/session-access/{zone_id}')
async def session_access_update(event_id: str, zone_id: str, data: SessionDecisionUpdate, db: AsyncSession = Depends(get_db), user: User = Depends(require_paid_event_admin)):
    # Lock the event to serialize bulk decisions and avoid lost concurrent changes.
    await access_event(event_id, db)
    await db.scalar(select(Event).where(Event.id == event_id).with_for_update())
    await _get_zone(event_id, zone_id, db)
    ids=set(data.guest_ids)
    found=set((await db.scalars(select(Guest.id).where(Guest.event_id == event_id, Guest.id.in_(ids)).order_by(Guest.id).with_for_update())).all())
    if found != ids: raise HTTPException(404, 'One or more guests do not belong to this event')
    for gid in sorted(ids):
        row=await db.scalar(select(GuestSessionAccess).where(GuestSessionAccess.guest_id == gid, GuestSessionAccess.zone_id == zone_id))
        if row is None:
            row=GuestSessionAccess(event_id=event_id, guest_id=gid, zone_id=zone_id)
            db.add(row)
        row.decision=data.decision
        row.updated_by=user.id
        row.updated_at=datetime.utcnow()
    await db.commit()
    return dict(updated=len(ids), decision=data.decision)


class SessionSeatingUpdate(BaseModel):
    mode: Literal['default', 'none', 'event', 'assigned']

@router.put('/{event_id}/session-access/{zone_id}/seating')
async def session_seating_update(event_id: str, zone_id: str, data: SessionSeatingUpdate, db: AsyncSession = Depends(get_db), user: User = Depends(require_paid_event_admin)):
    await access_event(event_id, db)
    await _get_zone(event_id, zone_id, db)
    event = await db.scalar(select(Event).where(Event.id == event_id).with_for_update())
    modes = dict((event.setup_preferences or {}).get('session_seating_modes', {}))
    if data.mode == 'default': modes.pop(zone_id, None)
    else: modes[zone_id] = data.mode
    event.setup_preferences = {**(event.setup_preferences or {}), 'session_seating_modes': modes}
    await db.commit()
    return dict(mode=data.mode)
