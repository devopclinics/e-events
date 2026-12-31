"""Guest-initiated attendance cancellation through a personal scoped link."""
import hashlib
import time
from datetime import datetime, timedelta, timezone
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Request, Response
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from ..database import get_db
from ..models import Event, Guest, GuestProfileAudit
from .. import ratelimit
from ..services.public_event_policy import require_public_invitation
from ..services.festiome_outbox import queue_guest_sync
from services.attendance_links import cancellation_guest_id, valid_cancellation_code
from .guests import _normalize_phone

router = APIRouter(prefix='/api/attendance/cancel', tags=['attendance-cancellation'])


class PhoneIn(BaseModel):
    phone: str = Field(min_length=7, max_length=40)


class CancelIn(PhoneIn):
    confirm: Literal[True]


async def protect(request, code, response, *, write=False):
    response.headers['Cache-Control'] = 'no-store'
    response.headers['Referrer-Policy'] = 'no-referrer'
    ip = request.headers.get('cf-connecting-ip') or (request.client.host if request.client else 'unknown')
    now = int(time.time())
    ip_key = hashlib.sha256(ip.encode()).hexdigest()
    code_key = hashlib.sha256(code.encode()).hexdigest()
    if not await ratelimit._hit(f'rl:cancel-ip:{ip_key}:{now//900}', 100, 900, fail_closed=True):
        raise HTTPException(429, 'Too many attempts. Please try again later.')
    if write and not await ratelimit._hit(f'rl:cancel-link:{code_key}:{now//900}', 10, 900, fail_closed=True):
        raise HTTPException(429, 'Too many attempts for this link. Please try again later.')


async def resolve(code, db, *, lock=False):
    guest_id = cancellation_guest_id(code)
    if not guest_id:
        raise HTTPException(404, 'This attendance link is unavailable. Please contact the organizer.')
    query = select(Guest).where(Guest.id == guest_id)
    if lock:
        query = query.with_for_update().execution_options(populate_existing=True)
    guest = await db.scalar(query)
    if not guest or not valid_cancellation_code(code, guest):
        raise HTTPException(404, 'This attendance link is unavailable. Please contact the organizer.')
    event = await db.get(Event, guest.event_id)
    if not event:
        raise HTTPException(404, 'This attendance link is unavailable.')
    await require_public_invitation(event, db)
    end = event.event_end_date or (event.event_date + timedelta(days=1))
    end = end.replace(tzinfo=timezone.utc) if end.tzinfo is None else end
    if datetime.now(timezone.utc) >= end:
        raise HTTPException(410, 'This event has finished. Please contact the organizer.')
    return guest, event


def match_phone(guest, supplied):
    actual = _normalize_phone(guest.phone or '')
    submitted = _normalize_phone(supplied)
    if not submitted or not actual or submitted != actual:
        raise HTTPException(404, 'That phone number does not match this personal link. Please check the number on your registration.')


async def restriction(guest, event, db):
    if guest.admitted:
        return 'You have already checked in. Please contact the organizer to change your attendance.'
    if event.junior_program_enabled or guest.is_junior:
        return 'Please contact the organizer to change a junior or guardian registration.'
    if guest.paid_ticket_order_id or (guest.rsvp_notes or '').startswith('Paid ticket order: '):
        return 'Use your purchase or order link to change a paid ticket.'
    from ..services.group_passes import active_group
    if await active_group(db, guest.id):
        return 'Please contact the organizer to change a shared group pass.'
    if event.rsvp_enabled is False or guest.rsvp_status not in ('confirmed', 'declined'):
        return 'This link can only release a confirmed place. Please contact the organizer.'
    return None


@router.get('/{code}')
async def info(code: str, request: Request, response: Response, db: AsyncSession = Depends(get_db)):
    await protect(request, code, response)
    _, event = await resolve(code, db)
    return {'event_name': event.name}


@router.post('/{code}/lookup')
async def lookup(code: str, body: PhoneIn, request: Request, response: Response, db: AsyncSession = Depends(get_db)):
    await protect(request, code, response, write=True)
    guest, event = await resolve(code, db)
    match_phone(guest, body.phone)
    reason = await restriction(guest, event, db)
    return {'event_name': event.name, 'guest_name': f'{guest.first_name} {guest.last_name}'.strip(),
        'already_declined': guest.rsvp_status == 'declined', 'can_cancel': not reason and guest.rsvp_status == 'confirmed',
        'message': reason}


@router.post('/{code}/confirm')
async def confirm(code: str, body: CancelIn, request: Request, response: Response, db: AsyncSession = Depends(get_db)):
    await protect(request, code, response, write=True)
    # Match before locking, then re-check the fresh locked row. The same guest
    # row lock is used by admission, so cancellation cannot race a check-in.
    guest, _ = await resolve(code, db)
    match_phone(guest, body.phone)
    guest, event = await resolve(code, db, lock=True)
    match_phone(guest, body.phone)
    reason = await restriction(guest, event, db)
    if reason:
        raise HTTPException(409, reason)
    changed = guest.rsvp_status == 'confirmed'
    if changed:
        previous_time = guest.rsvp_responded_at.isoformat() if guest.rsvp_responded_at else None
        guest.rsvp_status = 'declined'
        guest.rsvp_responded_at = datetime.now(timezone.utc).replace(tzinfo=None)
        db.add(GuestProfileAudit(event_id=event.id, guest_id=guest.id, actor_user_id='guest:self-cancel',
            before={'rsvp_status': 'confirmed', 'rsvp_responded_at': previous_time},
            after={'rsvp_status': 'declined', 'source': 'guest_self_cancellation'}))
        queue_guest_sync(db, guest, event=event)
        await db.commit()
    return {'event_name': event.name, 'guest_name': f'{guest.first_name} {guest.last_name}'.strip(),
        'cancelled': True, 'changed': changed, 'message': 'Your place has been released. Thank you for letting us know.'}
