from ..auth import require_event_org_admin
import random
from datetime import datetime
from fastapi import APIRouter, Depends, HTTPException, Response
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select, func
from sqlalchemy.exc import IntegrityError
from ..database import get_db
from ..models import Event, SeatingTable, Guest, Household, EventUser, EventUserSection, User, TableGroup, TableGroupTable, MenuCategory, MealService, GuestMealService
from ..schemas import (
    SeatingTableCreate, SeatingTableOut, SeatAssignRequest,
    TableGroupCreate, TableGroupOut, TableGroupTablesUpdate,
)
from ..auth import require_paid_event_admin, require_paid_event_member, is_org_manager, require_guest_export_access
from ..services.experience import sync_guest_progress

router = APIRouter()


async def group_table_ids(group_id: str, db: AsyncSession) -> set[str]:
    """Set of table ids that belong to a table group."""
    rows = (await db.execute(
        select(TableGroupTable.table_id).where(TableGroupTable.table_group_id == group_id)
    )).scalars().all()
    return set(rows)


async def _table_out(table: SeatingTable, db: AsyncSession) -> SeatingTableOut:
    count = await db.scalar(select(func.count(Guest.id)).where(Guest.table_id == table.id)) or 0
    return SeatingTableOut(id=table.id, event_id=table.event_id, name=table.name, capacity=table.capacity,
                           category=table.category, service_section=table.service_section, sort_order=table.sort_order or 0, assigned_count=count,
                           updated_at=table.updated_at)


def _clean_table_name(name: str) -> str:
    cleaned = " ".join((name or "").split())
    if not cleaned:
        raise HTTPException(400, "Table name is required")
    return cleaned


async def _ensure_unique_table_name(
    event_id: str,
    name: str,
    db: AsyncSession,
    *,
    exclude_id: str | None = None,
) -> str:
    cleaned = _clean_table_name(name)
    conditions = [
        SeatingTable.event_id == event_id,
        func.lower(SeatingTable.name) == cleaned.lower(),
    ]
    if exclude_id:
        conditions.append(SeatingTable.id != exclude_id)
    existing = await db.scalar(
        select(SeatingTable).where(*conditions)
    )
    if existing:
        raise HTTPException(409, f'A table named "{cleaned}" already exists for this event')
    return cleaned


# ── First-come-first-served seat picker (used by scanner.py at admit time) ────

async def _seat_state(table: SeatingTable, db: AsyncSession) -> tuple[set[int], set[int]]:
    """Returns (taken_seats, held_seats) for the table — both as int sets.
    A 'held' seat is one a paired guest is keeping for their unseated partner."""
    rows = (await db.execute(
        select(Guest.seat_number, Guest.held_seat).where(Guest.table_id == table.id)
    )).all()
    taken: set[int] = set()
    held: set[int] = set()
    for seat, hold in rows:
        if seat and seat.isdigit():
            taken.add(int(seat))
        if hold and hold.isdigit():
            held.add(int(hold))
    return taken, held


def _first_free(taken: set[int], held: set[int], capacity: int, skip_held: bool) -> int | None:
    """Lowest seat number in 1..capacity not in taken, optionally skipping held."""
    blocked = taken | held if skip_held else taken
    for n in range(1, capacity + 1):
        if n not in blocked:
            return n
    return None


async def assign_next_seat(guest: Guest, db: AsyncSession) -> str | None:
    """First-come-first-served seat assignment honoring couple pairings.

    Mutates guest.table_id / guest.seat_number / guest.held_seat in-place.
    Caller is responsible for commit.

    Returns None on success (guest seated, or nothing to do). Returns a short
    human-readable error string when the guest genuinely cannot be seated
    (pre-assigned table full, their table group full, or every table full) so
    admission paths can block instead of silently admitting a seatless guest.
    A guest at an event with no tables configured is *not* an error — we return
    None and the caller admits them without a seat (seating simply isn't used).
    """
    # Already fully seated (table AND seat) — nothing to do.
    if guest.table_id and guest.seat_number:
        return None

    # Pre-assigned to a table but no seat yet (e.g. manual table assignment, or
    # after an event reset that cleared seats) — give them a seat inside that
    # table instead of leaving them seatless. (ported from prod)
    if guest.table_id and not guest.seat_number:
        pre_table = await db.get(SeatingTable, guest.table_id)
        if pre_table:
            taken, held = await _seat_state(pre_table, db)
            seat = _first_free(taken, held, pre_table.capacity, skip_held=True)
            if seat is None:
                seat = _first_free(taken, set(), pre_table.capacity, skip_held=False)
            if seat is not None:
                guest.seat_number = str(seat)
                return None
            # Pre-assigned table is full — block rather than admit seatless.
            return f"{pre_table.name} is full — no seat available."
        return None  # dangling table_id; don't block admission

    tables = (await db.execute(
        select(SeatingTable).where(SeatingTable.event_id == guest.event_id).order_by(SeatingTable.sort_order, SeatingTable.name)
    )).scalars().all()
    if not tables:
        return None  # no tables configured; admit without seat (seating unused)

    event = await db.get(Event, guest.event_id)

    # Table Groups: if this guest is assigned to a group and the event enforces
    # it, restrict the candidate tables to that group's tables. All downstream
    # FCFS/partner/held-seat/capacity logic then operates on this subset, so the
    # existing rules are preserved unchanged. Guests with no group are unaffected.
    if guest.assigned_table_group_id and (event is None or event.enforce_table_groups):
        allowed_ids = await group_table_ids(guest.assigned_table_group_id, db)
        tables = [t for t in tables if t.id in allowed_ids]
        if not tables:
            grp = await db.get(TableGroup, guest.assigned_table_group_id)
            gname = grp.name if grp else "their table group"
            return f"Table group '{gname}' is full — no seat available."

    # Fill order within whatever set is eligible above (all tables, or the
    # guest's group). "sequential" (default) keeps sort_order/name — spread
    # via "random" only reorders candidates, it never changes which tables
    # are eligible.
    if event is not None and event.seat_assignment_order == "random":
        tables = list(tables)
        random.shuffle(tables)

    partner = await db.get(Guest, guest.partner_guest_id) if guest.partner_guest_id else None

    # Case 1 — partner is already seated. Join their table at the held seat
    # (if there is one), else the next free seat there.
    if partner and partner.table_id:
        partner_table = next((t for t in tables if t.id == partner.table_id), None)
        if partner_table:
            taken, held = await _seat_state(partner_table, db)
            target: int | None = None
            if partner.held_seat and partner.held_seat.isdigit():
                target = int(partner.held_seat)
                if target in taken:
                    target = None  # held seat got taken somehow; fall through
            if target is None:
                target = _first_free(taken, held, partner_table.capacity, skip_held=False)
            if target is not None:
                guest.table_id = partner_table.id
                guest.seat_number = str(target)
                # Release partner's hold now that we're sitting next to them.
                if partner.held_seat == str(target):
                    partner.held_seat = None
                return None
        # Partner's table is full — fall through to find any seat for this guest

    # Case 2 — guest is paired but partner not yet arrived: find table with
    # ≥2 contiguous free seats (ignoring held seats — we want a real pair).
    if partner and not partner.table_id:
        for table in tables:
            taken, held = await _seat_state(table, db)
            blocked = taken | held
            for n in range(1, table.capacity):
                if n not in blocked and (n + 1) not in blocked:
                    guest.table_id = table.id
                    guest.seat_number = str(n)
                    guest.held_seat = str(n + 1)
                    return None
        # No table has 2 contiguous seats — fall through to solo placement

    # Case 3 — solo guest, or paired fallback: lowest free non-held seat.
    for table in tables:
        taken, held = await _seat_state(table, db)
        seat = _first_free(taken, held, table.capacity, skip_held=True)
        if seat is not None:
            guest.table_id = table.id
            guest.seat_number = str(seat)
            return None

    # Last resort: every table is full when held seats are honored.
    # Take a held seat from the lowest table to avoid turning the guest away.
    for table in tables:
        taken, _ = await _seat_state(table, db)
        seat = _first_free(taken, set(), table.capacity, skip_held=False)
        if seat is not None:
            guest.table_id = table.id
            guest.seat_number = str(seat)
            return None

    # Every table is full — block rather than admit a seatless guest.
    return "All tables are full — no seat available."
    # No capacity anywhere — leave guest unseated.


# ── Tables CRUD ───────────────────────────────────────────────────────────────

@router.get("/{event_id}/tables", response_model=list[SeatingTableOut])
async def list_tables(event_id: str, db: AsyncSession = Depends(get_db), _: User = Depends(require_paid_event_member)):
    result = await db.execute(select(SeatingTable).where(SeatingTable.event_id == event_id).order_by(SeatingTable.sort_order, SeatingTable.name))
    tables = result.scalars().all()
    return [await _table_out(t, db) for t in tables]


@router.post("/{event_id}/tables", response_model=SeatingTableOut, status_code=201)
async def create_table(event_id: str, data: SeatingTableCreate, db: AsyncSession = Depends(get_db), _: User = Depends(require_paid_event_admin)):
    if not await db.get(Event, event_id):
        raise HTTPException(404, "Event not found")
    name = await _ensure_unique_table_name(event_id, data.name, db)
    table = SeatingTable(event_id=event_id, name=name, capacity=data.capacity, category=data.category,
                         sort_order=data.sort_order or 0, service_section=data.service_section)
    db.add(table)
    await db.commit()
    await db.refresh(table)
    return await _table_out(table, db)


@router.put("/{event_id}/tables/{table_id}", response_model=SeatingTableOut)
async def update_table(
    event_id: str, table_id: str, data: SeatingTableCreate,
    if_unmodified_since: datetime | None = None,
    protect_assigned: bool = False,
    db: AsyncSession = Depends(get_db), _: User = Depends(require_paid_event_admin),
):
    table = await db.scalar(select(SeatingTable).where(SeatingTable.id == table_id, SeatingTable.event_id == event_id).with_for_update())
    if not table or table.event_id != event_id:
        raise HTTPException(404, "Table not found")
    # Optional optimistic-concurrency guard, same pattern as task/event/guest/
    # permission updates: omitted by callers that don't track it (legacy UI).
    if if_unmodified_since is not None and table.updated_at and table.updated_at != if_unmodified_since:
        raise HTTPException(409, "This table was changed by another operator. Refresh and try again.")
    if protect_assigned:
        if data.capacity < 1:
            raise HTTPException(400, "A seating table needs at least one seat.")
        rows = (await db.execute(select(Guest.seat_number, Guest.held_seat).where(Guest.table_id == table_id))).all()
        occupied = [int(value) for row in rows for value in row if value and str(value).isdigit()]
        minimum = max(len(rows), max(occupied, default=0))
        if data.capacity != table.capacity and data.capacity < minimum:
            raise HTTPException(409, f"Capacity must be at least {minimum} to preserve assigned and reserved seats. Move those guests first.")
    table.name = await _ensure_unique_table_name(event_id, data.name, db, exclude_id=table_id)
    table.capacity = data.capacity
    if "service_section" in data.model_fields_set:
        table.service_section = (data.service_section or "").strip() or None
    table.category = data.category
    if data.sort_order is not None:
        table.sort_order = data.sort_order
    await db.commit()
    await db.refresh(table)
    return await _table_out(table, db)


async def delete_table_cascade(event_id: str, table_id: str, db: AsyncSession, *, require_empty: bool = False) -> bool:
    """Legacy deletion detaches guests; planner callers explicitly require an empty, unlinked table."""
    table = await db.scalar(select(SeatingTable).where(SeatingTable.id == table_id, SeatingTable.event_id == event_id).with_for_update())
    if not table or table.event_id != event_id:
        return False
    guests = (await db.execute(select(Guest).where(Guest.table_id == table_id))).scalars().all()
    if require_empty:
        if guests:
            raise HTTPException(409, "This table has assigned guests. Move them before removing the table.")
        linked = await db.scalar(select(TableGroupTable.id).where(TableGroupTable.table_id == table_id))
        default = await db.scalar(select(Household.id).where(Household.event_id == event_id, Household.default_table_id == table_id))
        if linked or default:
            raise HTTPException(409, "This table is linked to a seating group or household. Update those links before removing it.")
    for g in guests:
        g.table_id = None
        g.seat_number = None
    await db.delete(table)
    await db.commit()
    return True


@router.delete("/{event_id}/tables/{table_id}", status_code=204)
async def delete_table(event_id: str, table_id: str, require_empty: bool = False, db: AsyncSession = Depends(get_db), _: User = Depends(require_paid_event_admin)):
    if not await delete_table_cascade(event_id, table_id, db, require_empty=require_empty):
        raise HTTPException(404, "Table not found")


# ── Table Groups ──────────────────────────────────────────────────────────────

def _clean_group_name(name: str) -> str:
    cleaned = " ".join((name or "").split())
    if not cleaned:
        raise HTTPException(400, "Table group name is required")
    return cleaned


async def _ensure_unique_group_tag(event_id: str, tag: str, db: AsyncSession, *, exclude_id: str | None = None) -> str:
    cleaned = " ".join((tag or "").split())
    if not cleaned:
        raise HTTPException(400, "Table group tag is required")
    conditions = [TableGroup.event_id == event_id, func.lower(TableGroup.tag) == cleaned.lower()]
    if exclude_id:
        conditions.append(TableGroup.id != exclude_id)
    if await db.scalar(select(TableGroup).where(*conditions)):
        raise HTTPException(409, f'A table group with tag "{cleaned}" already exists for this event')
    return cleaned


async def _set_group_tables(group: TableGroup, table_ids: list[str], event_id: str, db: AsyncSession) -> None:
    """Replace a group's member tables. Validates ownership and single-group rule."""
    wanted = [tid for tid in dict.fromkeys(table_ids or [])]  # dedupe, keep order
    for tid in wanted:
        table = await db.get(SeatingTable, tid)
        if not table or table.event_id != event_id:
            raise HTTPException(404, f"Table {tid} not found for this event")
        owner = await db.scalar(
            select(TableGroupTable).where(
                TableGroupTable.table_id == tid,
                TableGroupTable.table_group_id != group.id,
            )
        )
        if owner:
            raise HTTPException(409, f'"{table.name}" already belongs to another table group')
    # Wipe and re-add.
    await db.execute(
        TableGroupTable.__table__.delete().where(TableGroupTable.table_group_id == group.id)
    )
    for tid in wanted:
        db.add(TableGroupTable(table_group_id=group.id, table_id=tid))


async def _apply_table_orders(orders: dict[str, int] | None, event_id: str, db: AsyncSession) -> None:
    """Set each table's sort_order from a {table_id: order} map (group edit)."""
    if not orders:
        return
    for tid, order in orders.items():
        t = await db.get(SeatingTable, tid)
        if t and t.event_id == event_id:
            t.sort_order = int(order)


async def _group_out(group: TableGroup, db: AsyncSession) -> TableGroupOut:
    # Member tables ordered by their sort_order, then name.
    rows = (await db.execute(
        select(SeatingTable.id, SeatingTable.capacity)
        .join(TableGroupTable, TableGroupTable.table_id == SeatingTable.id)
        .where(TableGroupTable.table_group_id == group.id)
        .order_by(SeatingTable.sort_order, SeatingTable.name)
    )).all()
    table_ids = [r[0] for r in rows]
    total_seats = sum(int(r[1]) for r in rows)
    assigned = await db.scalar(
        select(func.count(Guest.id)).where(Guest.assigned_table_group_id == group.id)
    ) or 0
    seated = 0
    if table_ids:
        seated = await db.scalar(
            select(func.count(Guest.id)).where(
                Guest.assigned_table_group_id == group.id,
                Guest.table_id.in_(table_ids),
            )
        ) or 0
    return TableGroupOut(
        id=group.id, event_id=group.event_id, name=group.name, tag=group.tag,
        description=group.description, sort_order=group.sort_order or 0, table_ids=table_ids,
        assigned_guest_count=int(assigned), seated_guest_count=int(seated),
        total_seats=int(total_seats),
        remaining_seats=int(total_seats) - int(assigned),
        over_capacity=int(assigned) > int(total_seats),
    )


@router.get("/{event_id}/table-groups", response_model=list[TableGroupOut])
async def list_table_groups(event_id: str, db: AsyncSession = Depends(get_db), _: User = Depends(require_paid_event_member)):
    groups = (await db.execute(
        select(TableGroup).where(TableGroup.event_id == event_id).order_by(TableGroup.sort_order, TableGroup.name)
    )).scalars().all()
    return [await _group_out(g, db) for g in groups]


@router.post("/{event_id}/table-groups", response_model=TableGroupOut, status_code=201)
async def create_table_group(event_id: str, data: TableGroupCreate, db: AsyncSession = Depends(get_db), _: User = Depends(require_paid_event_admin)):
    if not await db.get(Event, event_id):
        raise HTTPException(404, "Event not found")
    name = _clean_group_name(data.name)
    tag = await _ensure_unique_group_tag(event_id, data.tag or name, db)
    group = TableGroup(event_id=event_id, name=name, tag=tag, description=data.description,
                       sort_order=data.sort_order or 0)
    db.add(group)
    await db.flush()
    if data.table_ids:
        await _set_group_tables(group, data.table_ids, event_id, db)
    await _apply_table_orders(data.table_orders, event_id, db)
    await db.commit()
    await db.refresh(group)
    return await _group_out(group, db)


@router.put("/{event_id}/table-groups/{group_id}", response_model=TableGroupOut)
async def update_table_group(event_id: str, group_id: str, data: TableGroupCreate, db: AsyncSession = Depends(get_db), _: User = Depends(require_paid_event_admin)):
    group = await db.get(TableGroup, group_id)
    if not group or group.event_id != event_id:
        raise HTTPException(404, "Table group not found")
    group.name = _clean_group_name(data.name)
    group.tag = await _ensure_unique_group_tag(event_id, data.tag or group.name, db, exclude_id=group_id)
    group.description = data.description
    if data.sort_order is not None:
        group.sort_order = data.sort_order
    if data.table_ids is not None:
        await _set_group_tables(group, data.table_ids, event_id, db)
    await _apply_table_orders(data.table_orders, event_id, db)
    await db.commit()
    await db.refresh(group)
    return await _group_out(group, db)


@router.put("/{event_id}/table-groups/{group_id}/tables", response_model=TableGroupOut)
async def set_table_group_tables(event_id: str, group_id: str, data: TableGroupTablesUpdate, db: AsyncSession = Depends(get_db), _: User = Depends(require_paid_event_admin)):
    group = await db.get(TableGroup, group_id)
    if not group or group.event_id != event_id:
        raise HTTPException(404, "Table group not found")
    await _set_group_tables(group, data.table_ids, event_id, db)
    await db.commit()
    await db.refresh(group)
    return await _group_out(group, db)


async def delete_table_group_cascade(event_id: str, group_id: str, db: AsyncSession) -> bool:
    """Shared cascade-delete body used by both the internal admin endpoint
    below and the public API's write endpoint. Unlike tables, a group blocks
    (409) while any guest is still assigned — caller must reassign first.
    Returns False if the group doesn't exist in this event."""
    group = await db.get(TableGroup, group_id)
    if not group or group.event_id != event_id:
        return False
    assigned = await db.scalar(select(func.count(Guest.id)).where(Guest.assigned_table_group_id == group_id)) or 0
    if assigned:
        raise HTTPException(
            409,
            f"{assigned} guest(s) are assigned to this group — reassign them first, then delete.",
        )
    await db.execute(TableGroupTable.__table__.delete().where(TableGroupTable.table_group_id == group_id))
    # Drop any team-member section assignments pointing at this group (explicit so
    # it works on sqlite test DBs too, not just via Postgres ON DELETE CASCADE).
    await db.execute(EventUserSection.__table__.delete().where(EventUserSection.table_group_id == group_id))
    await db.delete(group)
    await db.commit()
    return True


@router.delete("/{event_id}/table-groups/{group_id}", status_code=204)
async def delete_table_group(event_id: str, group_id: str, db: AsyncSession = Depends(get_db), _: User = Depends(require_paid_event_admin)):
    if not await delete_table_group_cascade(event_id, group_id, db):
        raise HTTPException(404, "Table group not found")


# ── Seating chart ─────────────────────────────────────────────────────────────

@router.get("/{event_id}/seating")
async def seating_chart(event_id: str, db: AsyncSession = Depends(get_db), _: User = Depends(require_paid_event_member)):
    """Full chart: each table with all seat slots (filled and empty)."""
    tables = (await db.execute(select(SeatingTable).where(SeatingTable.event_id == event_id).order_by(SeatingTable.sort_order, SeatingTable.name))).scalars().all()
    guests = (await db.execute(select(Guest).where(Guest.event_id == event_id, Guest.table_id.isnot(None)))).scalars().all()

    by_table: dict[str, list] = {}
    for g in guests:
        by_table.setdefault(g.table_id, []).append(g)

    chart = []
    for t in tables:
        assigned = sorted(by_table.get(t.id, []), key=lambda g: int(g.seat_number or 0) if (g.seat_number or "").isdigit() else 0)
        seats = []
        assigned_nums = {g.seat_number for g in assigned}
        reserved = {g.held_seat: g.partner_guest_id for g in assigned if g.held_seat}
        for i in range(1, t.capacity + 1):
            seat_str = str(i)
            g = next((x for x in assigned if x.seat_number == seat_str), None)
            if g:
                seats.append({"seat": seat_str, "guest_id": g.id, "name": f"{g.first_name} {g.last_name}", "admitted": g.admitted, "meal_served": g.meal_served, "is_vip": g.is_vip})
            else:
                seats.append({"seat": seat_str, "guest_id": None, "name": None, "admitted": False, "meal_served": False, "reserved": seat_str in reserved, "reserved_for_guest_id": reserved.get(seat_str)})
        # Guests with non-numeric or out-of-range seats
        for g in assigned:
            if g.seat_number not in assigned_nums or not (g.seat_number or "").isdigit() or int(g.seat_number) > t.capacity:
                seats.append({"seat": g.seat_number, "guest_id": g.id, "name": f"{g.first_name} {g.last_name}", "admitted": g.admitted, "meal_served": g.meal_served, "is_vip": g.is_vip})
        chart.append({"id": t.id, "name": t.name, "capacity": t.capacity, "category": t.category, "seats": seats})
    return chart


# Minimal, read-only print data uses the same permission as guest exports.
@router.get("/{event_id}/guests/export/name-tags")
async def name_tag_roster(event_id: str, response: Response, db: AsyncSession = Depends(get_db), _: User = Depends(require_guest_export_access)):
    event = await db.get(Event, event_id)
    if not event:
        raise HTTPException(404, "Event not found")
    guests = (await db.execute(select(
        Guest.id, Guest.event_id, Guest.first_name, Guest.last_name,
        Guest.rsvp_status, Guest.table_id, Guest.seat_number,
    ).where(Guest.event_id == event_id, Guest.rsvp_status == "confirmed", Guest.is_test.is_not(True))
      .order_by(Guest.last_name, Guest.first_name, Guest.id))).mappings().all()
    tables = (await db.execute(select(
        SeatingTable.id, SeatingTable.event_id, SeatingTable.name, SeatingTable.sort_order,
    ).where(SeatingTable.event_id == event_id).order_by(SeatingTable.sort_order, SeatingTable.name))).mappings().all()
    response.headers["Cache-Control"] = "no-store"
    response.headers["Referrer-Policy"] = "no-referrer"
    return {
        "event": {"id": event.id, "name": event.name, "event_date": event.event_date, "timezone": event.timezone},
        "guests": [dict(row) for row in guests],
        "tables": [dict(row) for row in tables],
    }


# ── Auto-assign ───────────────────────────────────────────────────────────────

@router.post("/{event_id}/seating/auto-assign")
async def auto_assign(event_id: str, clear: bool = False, db: AsyncSession = Depends(get_db), _: User = Depends(require_paid_event_admin)):
    if not await db.get(Event, event_id):
        raise HTTPException(404, "Event not found")

    if clear:
        all_g = (await db.execute(select(Guest).where(Guest.event_id == event_id))).scalars().all()
        for g in all_g:
            g.table_id = None
            g.seat_number = None
        await db.flush()

    tables = (await db.execute(select(SeatingTable).where(SeatingTable.event_id == event_id).order_by(SeatingTable.sort_order, SeatingTable.name))).scalars().all()
    if not tables:
        raise HTTPException(400, "No tables defined — create tables first")

    unassigned = (await db.execute(
        select(Guest).where(Guest.event_id == event_id, Guest.table_id.is_(None)).order_by(Guest.last_name, Guest.first_name)
    )).scalars().all()

    # Seat each guest via the shared FCFS picker so table-group restrictions,
    # partner pairing, held seats and capacity are all honored consistently.
    assigned_count = 0
    for guest in unassigned:
        await assign_next_seat(guest, db)
        if guest.table_id:
            assigned_count += 1
        await db.flush()

    await db.commit()
    return {"assigned": assigned_count, "unassigned": len(unassigned) - assigned_count}


# ── Per-guest seat assignment ─────────────────────────────────────────────────

@router.patch("/{event_id}/guests/{guest_id}/seat")
async def assign_seat(
    event_id: str,
    guest_id: str,
    body: SeatAssignRequest,
    respect_reserved: bool = False,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(require_paid_event_member),
):
    _ev = await db.get(Event, event_id)
    if not await is_org_manager(current_user, _ev.org_id if _ev else None, db):
        eu = await db.scalar(select(EventUser).where(EventUser.event_id == event_id, EventUser.user_id == current_user.id))
        if not eu or not eu.can_reassign_seats:
            raise HTTPException(403, "You don't have permission to reassign seats")

    guest = await db.get(Guest, guest_id)
    if not guest or guest.event_id != event_id:
        raise HTTPException(404, "Guest not found")

    if body.table_id:
        table = await db.get(SeatingTable, body.table_id)
        if not table or table.event_id != event_id:
            raise HTTPException(404, "Table not found")

        # Table Groups: a grouped guest may only be seated within their group.
        if guest.assigned_table_group_id and (_ev is None or _ev.enforce_table_groups):
            allowed_ids = await group_table_ids(guest.assigned_table_group_id, db)
            if body.table_id not in allowed_ids:
                group = await db.get(TableGroup, guest.assigned_table_group_id)
                gname = group.name if group else "their table group"
                raise HTTPException(
                    409,
                    f"{guest.first_name} {guest.last_name} is assigned to "
                    f"'{gname}' and cannot be seated at this table.",
                )

        # Capacity guard: a table can't hold more guests than it has seats. This
        # catches table-only assignments (no seat number), which the seat-clash
        # check below can't see. Counts other guests already on the table; the
        # guest themselves is excluded so re-seating within the table is fine.
        # (The QR/manual scan path enforces capacity separately via
        # assign_next_seat, so it is unaffected.)
        if guest.table_id != body.table_id:
            others = await db.scalar(
                select(func.count(Guest.id)).where(
                    Guest.table_id == body.table_id, Guest.id != guest_id
                )
            ) or 0
            if others >= table.capacity:
                raise HTTPException(409, f"{table.name} is full (capacity {table.capacity}).")

    # Seat must be within the table's capacity (1..capacity), same as the
    # guest-edit modal. Bounding to capacity makes concurrent manual assignment
    # overflow-proof — only `capacity` distinct seats exist and the unique index
    # rejects duplicates.
    if body.table_id and body.seat_number:
        if not str(body.seat_number).isdigit() or not (1 <= int(body.seat_number) <= table.capacity):
            raise HTTPException(400, f"Seat number must be between 1 and {table.capacity} for {table.name}.")

    if respect_reserved and body.table_id and body.seat_number:
        holder = await db.scalar(select(Guest).where(
            Guest.event_id == event_id, Guest.table_id == body.table_id,
            Guest.held_seat == body.seat_number, Guest.id != guest_id,
        ))
        if holder and holder.partner_guest_id != guest.id:
            raise HTTPException(409, "This seat is reserved for another guest. Refresh the guest list and choose another seat.")

    # Reject a seat already held by another guest on the same table — keeps this
    # path consistent with the guest-edit modal (guests.py::update_guest) so the
    # seating chart can't silently double-book a seat. Checked on the *intended*
    # values before mutating `guest`, so the query doesn't autoflush our pending
    # change into the unique index.
    if body.table_id and body.seat_number:
        clash = await db.scalar(
            select(Guest).where(
                Guest.event_id == event_id,
                Guest.table_id == body.table_id,
                Guest.seat_number == body.seat_number,
                Guest.id != guest_id,
            )
        )
        if clash:
            raise HTTPException(
                409,
                f"Seat {body.seat_number} on that table is already taken by "
                f"{clash.first_name} {clash.last_name}.",
            )

    guest.table_id = body.table_id
    guest.seat_number = body.seat_number

    # The check above closes the common case; the unique index is the backstop
    # against a concurrent assignment that slips between check and commit.
    try:
        await db.commit()
    except IntegrityError:
        await db.rollback()
        raise HTTPException(
            409,
            f"Seat {body.seat_number} on that table was just taken — "
            "refresh and pick another seat.",
        )
    await sync_guest_progress(event_id, guest.id, db, source="admin")
    await db.commit()
    return {"ok": True, "table_id": guest.table_id, "seat_number": guest.seat_number}


# ── Mark meal served ──────────────────────────────────────────────────────────

@router.patch("/{event_id}/guests/{guest_id}/meal-served")
async def mark_meal_served(
    event_id: str,
    guest_id: str,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(require_paid_event_member),
):
    _ev = await db.get(Event, event_id)
    from ..services.meal_attendance import require_meal_event
    require_meal_event(_ev, current_user)
    if not await is_org_manager(current_user, _ev.org_id if _ev else None, db):
        eu = await db.scalar(select(EventUser).where(EventUser.event_id == event_id, EventUser.user_id == current_user.id))
        if not eu:
            raise HTTPException(403, "You are not assigned to this event")
    guest = await db.get(Guest, guest_id)
    if not guest or guest.event_id != event_id:
        raise HTTPException(404, "Guest not found")
    eu = await db.scalar(select(EventUser).where(EventUser.event_id == event_id, EventUser.user_id == current_user.id))
    if eu and eu.guest_service_scoped:
        from ..services.guest_services import guest_scope
        await guest_scope(_ev,current_user,guest,db,permission='can_manage_meals')
    # Dual-write into the per-category fulfillment table (Track B) only when
    # there's exactly one selectable category — otherwise which one the
    # organizer meant is ambiguous, and the frontend switches to per-category
    # buttons instead of this single legacy one once there are 2+.
    selectable = (await db.execute(
        select(MenuCategory.id).where(MenuCategory.event_id == event_id, MenuCategory.display_only.is_(False))
    )).scalars().all()
    if len(selectable) != 1 and eu and eu.guest_service_scoped:
        raise HTTPException(409,'Choose a specific meal service in Guest Services')
    if len(selectable) != 1:
        guest.meal_served = True
    if len(selectable) == 1:
        from .menu import fulfill_category
        await fulfill_category(event_id,selectable[0],guest.id,None,db,current_user,enforce_service_limits=True)
    await sync_guest_progress(event_id, guest.id, db, source="staff", actor_user_id=current_user.id)
    await db.commit()
    return {"ok": True}


# ── Member seat permission ────────────────────────────────────────────────────

@router.get("/{event_id}/members/access-profiles")
async def list_access_profiles(event_id: str, _: User = Depends(require_event_org_admin)):
    from ..staff_permissions import access_profiles
    return access_profiles()


@router.patch("/{event_id}/members/{user_id}/permissions")
async def update_member_permissions(
    event_id: str,
    user_id: str,
    body: dict,
    db: AsyncSession = Depends(get_db),
    _: User = Depends(require_event_org_admin),
):
    eu = await db.scalar(select(EventUser).where(EventUser.event_id == event_id, EventUser.user_id == user_id).with_for_update())
    if not eu:
        raise HTTPException(404, "Member not found")
    from .team_groups import require_custom
    await require_custom(db,event_id,[eu.id],'event','access')
    from ..models import StaffAccessAudit
    audit_fields = ("event_role", "access_level", "feature_permissions", "can_view_guests", "can_manage_guests", "can_manage_menu", "can_reassign_seats", "can_view_dashboard", "can_view_planner", "can_manage_planner_tasks", "can_manage_planner_budget", "can_manage_planner_vendors", "can_manage_planner_documents", "can_manage_planner_runsheet")
    previous_access = {key: getattr(eu, key) for key in audit_fields}
    if "access_profile" in body:
        from ..staff_permissions import access_profile_patch
        if any(key in body for key in audit_fields):
            raise HTTPException(422, "Choose a role or customize permissions in a separate save")
        if eu.guest_service_scoped:
            raise HTTPException(409, "Use Guest Services assignment permissions for scoped staff")
        patch = access_profile_patch(body["access_profile"])
        event = await db.get(Event, event_id)
        if event.junior_program_enabled and patch['event_role'] == 'manager' and eu.event_role != 'manager':
            raise HTTPException(409, 'This event uses Juniors permissions. Configure its team access in Festio Juniors before assigning a manager role.')
        body = {**body, **patch}
    if eu.feature_permissions is not None:
        from ..auth import _org_role
        event = await db.get(Event, event_id)
        if not _.is_platform_superadmin and await _org_role(_, event.org_id, db) not in ("owner", "admin"):
            raise HTTPException(403, "Only organization administrators can change restricted staff permissions")
    # Optional optimistic-concurrency guard: two admins opening this member's
    # row at once shouldn't have the second save silently overwrite the
    # first's permission change. Omitted by callers that don't track it.
    if_unmodified_since = body.get("if_unmodified_since")
    if if_unmodified_since:
        expected = datetime.fromisoformat(str(if_unmodified_since).replace("Z", "+00:00")).replace(tzinfo=None)
        if eu.updated_at and eu.updated_at != expected:
            raise HTTPException(409, "This member's permissions were changed by another operator. Refresh and try again.")
    if eu.guest_service_scoped and any(body.get(k) for k in ("can_reassign_seats", "can_manage_menu", "can_view_dashboard", "can_view_guests", "can_manage_guests")):
        raise HTTPException(409, "Remove scoped Guest Services access before granting event-wide guest operations")
    if "can_reassign_seats" in body:
        eu.can_reassign_seats = bool(body["can_reassign_seats"])
    if "can_manage_menu" in body:
        eu.can_manage_menu = bool(body["can_manage_menu"])
    if "can_view_dashboard" in body:
        eu.can_view_dashboard = bool(body["can_view_dashboard"])
    if "can_view_guests" in body:
        eu.can_view_guests = bool(body["can_view_guests"])
        if not eu.can_view_guests:
            eu.can_manage_guests = False
    if "can_manage_guests" in body:
        eu.can_manage_guests = bool(body["can_manage_guests"])
        if eu.can_manage_guests:
            eu.can_view_guests = True
    planner_fields = (
        "can_view_planner", "can_manage_planner_tasks", "can_manage_planner_budget",
        "can_manage_planner_vendors", "can_manage_planner_documents", "can_manage_planner_runsheet",
    )
    for field in planner_fields:
        if field in body:
            setattr(eu, field, bool(body[field]))
    if any(getattr(eu, field) for field in planner_fields[1:]):
        eu.can_view_planner = True
    if not eu.can_view_planner:
        for field in planner_fields[1:]:
            setattr(eu, field, False)
    if "event_role" in body:
        role = str(body["event_role"] or "staff")
        if role not in ("staff", "manager"):
            raise HTTPException(400, "event_role must be staff or manager")
        if eu.guest_service_scoped and role == "manager":
            raise HTTPException(409, "Remove scoped Guest Services access before granting event manager access")
        eu.event_role = role
        if role == "manager":
            eu.can_manage_menu = True
            eu.can_view_dashboard = True
            eu.can_view_guests = True
            eu.can_manage_guests = True
            eu.can_view_planner = True
            for field in planner_fields[1:]:
                setattr(eu, field, True)
        else:
            eu.access_level = "edit"
    if "access_level" in body:
        level = str(body["access_level"] or "edit")
        if level not in ("edit", "view"):
            raise HTTPException(400, "access_level must be edit or view")
        eu.access_level = level
    if eu.feature_permissions is not None and "feature_permissions" not in body:
        # Compatibility clients may still submit the individual capability flags.
        # Update the same allowlist, rather than leave contradictory permissions.
        policy = dict(eu.feature_permissions)
        groups = {
            "guests": ("can_view_guests", "can_manage_guests"),
            "overview": ("can_view_dashboard", None),
            "seating": (None, "can_reassign_seats"),
            "menu": (None, "can_manage_menu"),
            "planner": ("can_view_planner", None),
        }
        changed = False
        for feature, (view_field, manage_field) in groups.items():
            if any(field in body for field in (view_field, manage_field) if field):
                changed = True
                level = "manage" if manage_field and getattr(eu, manage_field) else "view" if view_field and getattr(eu, view_field) else None
                if level: policy[feature] = level
                else: policy.pop(feature, None)
        if changed: body["feature_permissions"] = policy
    if "feature_permissions" in body:
        from ..staff_permissions import validate_policy
        policy = validate_policy(body["feature_permissions"])
        # Only organization administrators can establish or broaden a policy.
        from ..auth import _org_role
        event = await db.get(Event, event_id)
        if not _.is_platform_superadmin and await _org_role(_, event.org_id, db) not in ("owner", "admin"):
            raise HTTPException(403, "Only organization administrators can change feature access")
        if eu.guest_service_scoped and any(key != "guestservices" for key in policy):
            raise HTTPException(409, "Use Guest Services assignment permissions for scoped staff")
        eu.feature_permissions = policy
        eu.can_view_guests = policy.get("guests") in ("view", "manage")
        eu.can_manage_guests = policy.get("guests") == "manage"
        eu.can_view_dashboard = policy.get("overview") in ("view", "manage")
        eu.can_reassign_seats = policy.get("seating") == "manage"
        eu.can_manage_menu = policy.get("menu") == "manage"
        eu.can_view_planner = policy.get("planner") in ("view", "manage")
        for field in planner_fields[1:]:
            setattr(eu, field, policy.get("planner") == "manage")
    # Revoke persistent community staff membership when narrowing access.
    # Guest identities are separate and remain unaffected. Grants are reconciled
    # only by a fresh token exchange after this transaction commits.
    event = await db.get(Event, event_id)
    target = await db.get(User, user_id)
    from ..auth import _org_role
    if event.festiome_id and target and await _org_role(target, event.org_id, db) not in ("owner", "admin"):
        if previous_access["feature_permissions"] != eu.feature_permissions or previous_access["access_level"] != eu.access_level or previous_access["event_role"] != eu.event_role:
            from ..services.festiome_client import get_festiome_client, FestioMeUnavailable
            client = get_festiome_client()
            if not client.configured:
                raise HTTPException(503, "FestioMe must be available to revoke this staff member's community access")
            try:
                await client.remove_user(event_id, target.firebase_uid or target.id)
            except FestioMeUnavailable as exc:
                raise HTTPException(503, str(exc)) from exc
    db.add(StaffAccessAudit(actor_id=_.id, subject_id=user_id, event_id=event_id, scope="event_features", before=previous_access, after={key: getattr(eu, key) for key in audit_fields}))
    await db.commit()
    return {"ok": True}


@router.put("/{event_id}/members/{user_id}/sections")
async def set_member_sections(
    event_id: str,
    user_id: str,
    body: dict,
    db: AsyncSession = Depends(get_db),
    _: User = Depends(require_paid_event_admin),
):
    """Set the table groups (sections) this member is allowed to check guests into.
    Body: {table_group_ids: [...]}. An empty list = unrestricted ("All sections")."""
    eu = await db.scalar(select(EventUser).where(EventUser.event_id == event_id, EventUser.user_id == user_id))
    if not eu:
        raise HTTPException(404, "Member not found")
    ids = list(dict.fromkeys(body.get("table_group_ids") or []))  # de-dupe, keep order
    if ids:
        valid = set((await db.execute(
            select(TableGroup.id).where(TableGroup.event_id == event_id, TableGroup.id.in_(ids))
        )).scalars())
        bad = [i for i in ids if i not in valid]
        if bad:
            raise HTTPException(404, "One or more sections are not table groups on this event")
    # Replace the member's section set.
    await db.execute(EventUserSection.__table__.delete().where(EventUserSection.event_user_id == eu.id))
    for tg_id in ids:
        db.add(EventUserSection(event_user_id=eu.id, table_group_id=tg_id))
    await db.commit()
    return {"ok": True, "section_group_ids": ids}
