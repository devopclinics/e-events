"""Personal, cancellation-only links. They never expose a guest's pass token."""
import base64
import hashlib
import hmac
import re
import uuid
from urllib.parse import urlsplit

CODE_RE = re.compile(r'^[A-Za-z0-9_-]{46}$')
PLACEHOLDER_RE = re.compile(r'\{\{\s*cancel_link\s*\}\}')


def cancellation_code(guest):
    try:
        identity = uuid.UUID(str(guest.id))
    except (ValueError, TypeError, AttributeError):
        return ''
    if not getattr(guest, 'qr_token', None):
        return ''
    payload = f'festio:attendance-cancel:v1:{guest.event_id}:{identity}'.encode()
    signature = hmac.new(guest.qr_token.encode(), payload, hashlib.sha256).digest()[:18]
    return base64.urlsafe_b64encode(identity.bytes + signature).decode().rstrip('=')


def cancellation_guest_id(code):
    if not CODE_RE.fullmatch(code or ''):
        return None
    try:
        raw = base64.urlsafe_b64decode(code + '==')
        return str(uuid.UUID(bytes=raw[:16])) if len(raw) == 34 else None
    except (ValueError, TypeError):
        return None


def valid_cancellation_code(code, guest):
    expected = cancellation_code(guest)
    return bool(expected) and hmac.compare_digest(code, expected)


def cancellation_link(event, guest):
    if not event or not guest or getattr(event, 'status', '') != 'active' or getattr(event, 'cancelled', False):
        return ''
    if (getattr(event, 'rsvp_enabled', True) is False or not getattr(guest, 'phone', None)
            or getattr(guest, 'rsvp_status', '') != 'confirmed' or getattr(guest, 'admitted', False)
            or getattr(guest, 'is_junior', False) or getattr(event, 'junior_program_enabled', False)
            or getattr(guest, 'paid_ticket_order_id', None)
            or (getattr(guest, 'rsvp_notes', '') or '').startswith('Paid ticket order: ')):
        return ''
    base = urlsplit((getattr(event, 'checkin_base_url', '') or '').strip())
    if base.scheme not in ('https', 'http') or not base.netloc or base.username or base.password or base.query or base.fragment:
        return ''
    code = cancellation_code(guest)
    return f'{base.scheme}://{base.netloc}{base.path.rstrip("/")}/not-coming/{code}' if code else ''


def replace_cancellation_link(message, link):
    return PLACEHOLDER_RE.sub(lambda _: link, message)
