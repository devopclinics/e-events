"""Custody protections outlive the event's feature switch."""
from fastapi import HTTPException
from sqlalchemy import select
from ..models import Event
from ..junior_models import JuniorChild, JuniorVolunteerShift, JuniorVolunteerHandover


async def lock_event(db, event_id):
    # All custody writes and disable/delete checks use this lock first. Refresh
    # the identity map after waiting so permissions cannot use an old flag.
    event = await db.scalar(select(Event).where(Event.id == event_id)
                            .with_for_update().execution_options(populate_existing=True))
    if not event:
        raise HTTPException(404, 'Event not found')
    return event


async def require_safe_disable(db, event):
    active_child = await db.scalar(select(JuniorChild.id).where(
        JuniorChild.event_id == event.id,
        JuniorChild.location.not_in(('not_arrived', 'released'))).limit(1))
    if active_child:
        raise HTTPException(409, 'Children are still in Juniors custody. Resolve all pickups and outstanding returns before turning Juniors off.')
    active_shift = await db.scalar(select(JuniorVolunteerShift.id).where(
        JuniorVolunteerShift.event_id == event.id,
        JuniorVolunteerShift.checked_in_at.is_not(None),
        JuniorVolunteerShift.checked_out_at.is_(None)).limit(1))
    pending_handover = await db.scalar(select(JuniorVolunteerHandover.id).where(
        JuniorVolunteerHandover.event_id == event.id,
        JuniorVolunteerHandover.status.in_(('pending', 'attention'))).limit(1))
    if active_shift or pending_handover:
        raise HTTPException(409, 'Finish active volunteer shifts and resolve pending handovers before turning Juniors off.')
