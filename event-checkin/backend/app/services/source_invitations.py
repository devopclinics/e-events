"""Freeze only newly imported source contacts into the existing SMS scheduler."""
import re
import uuid
from datetime import datetime
from ..models import ScheduledCommunication, ScheduledCommunicationDelivery


def phone_key(phone):
    digits = re.sub(r'\D', '', phone or '')
    return '1' + digits if len(digits) == 10 else digits


async def queue_new_contacts(db, event, guests, existing_phones):
    if not guests or not event.source_auto_invite_sms:
        return
    communication = ScheduledCommunication(
        id=str(uuid.uuid5(uuid.NAMESPACE_URL, 'festio:source-sms:' + event.id + ':' + ','.join(sorted(g.id for g in guests)))),
        event_id=event.id, name='Automatic SMS invitations · spreadsheet sync',
        communication_type='invitation', source_sync_invitation=True,
        trigger_type='absolute', scheduled_for_utc=datetime.utcnow(),
        timezone=event.timezone or 'UTC', channels=['sms'],
        audience_type='not_invited', audience_mode='frozen', status='scheduled',
    )
    db.add(communication)
    await db.flush()
    seen = {phone_key(p) for p in existing_phones if p}
    for guest in guests:
        key = phone_key(guest.phone)
        repeated = bool(key and key in seen)
        db.add(ScheduledCommunicationDelivery(communication_id=communication.id,
            guest_id=guest.id, status='skipped' if repeated else 'pending',
            error='This phone already exists in the event; review before inviting.' if repeated else None))
        if key:
            seen.add(key)
