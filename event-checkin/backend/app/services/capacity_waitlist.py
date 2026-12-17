"""Opt-in confirmed-place waiting lists for invitation-only registration."""
from sqlalchemy import select,func
from ..models import Guest

def enabled(event):return (event.setup_preferences or {}).get('capacity_waitlist_enabled') is True
async def confirmed_count(db,event):
    return await db.scalar(select(func.count()).select_from(Guest).where(Guest.event_id==event.id,Guest.rsvp_status=='confirmed')) or 0
async def full(db,event):
    return enabled(event) and event.rsvp_capacity is not None and await confirmed_count(db,event)>=event.rsvp_capacity
