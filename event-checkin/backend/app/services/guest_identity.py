"""Resolve only explicitly approved guest aliases, never shared-phone guesses."""
import hashlib
import json
from sqlalchemy import or_, select
from ..models import Guest, GuestIdentityAlias


def token_hash(token):
    return hashlib.sha256(token.encode()).hexdigest() if token else None


def source_key(first_name, last_name, phone):
    # Importer provides an E.164-normalized phone. Without it, alias matching
    # would make an unrelated namesake indistinguishable; fall back to names.
    if not phone:
        return None
    parts = [' '.join((v or '').casefold().split()) for v in (first_name, last_name, phone)]
    return token_hash(json.dumps(parts, ensure_ascii=True))


def guest_token_matches(kind, token):
    if kind not in ('invite_token', 'qr_token'):
        raise ValueError('Unsupported guest token type')
    if not token:
        return getattr(Guest, kind) == token
    column = GuestIdentityAlias.invite_hash if kind == 'invite_token' else GuestIdentityAlias.qr_hash
    aliases = select(GuestIdentityAlias.guest_id).where(column == token_hash(token))
    return or_(getattr(Guest, kind) == token, Guest.id.in_(aliases))


async def imported_guest_alias(db, event_id, first, last, phone):
    key = source_key(first, last, phone)
    if not key:
        return None
    # Reject conflicting mappings instead of silently choosing an identity.
    matches = (await db.execute(select(Guest).join(
        GuestIdentityAlias, GuestIdentityAlias.guest_id == Guest.id
    ).where(Guest.event_id == event_id, GuestIdentityAlias.event_id == event_id,
            GuestIdentityAlias.source_key == key))).scalars().unique().all()
    return matches[0] if len(matches) == 1 else None


async def remember_source_identity(db, guest):
    key = source_key(guest.first_name, guest.last_name, guest.phone)
    if not key:
        return
    existing = await db.scalar(select(GuestIdentityAlias.retired_guest_id).where(
        GuestIdentityAlias.event_id == guest.event_id,
        GuestIdentityAlias.guest_id == guest.id,
        GuestIdentityAlias.source_key == key,
    ).limit(1))
    if not existing:
        import uuid
        db.add(GuestIdentityAlias(retired_guest_id=str(uuid.uuid4()),
            event_id=guest.event_id, guest_id=guest.id, source_key=key))
