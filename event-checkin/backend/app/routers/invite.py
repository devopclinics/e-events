"""Public invite & RSVP router — no authentication required.

Endpoints:
  GET  /api/invite/{event_id}              — public event page data + questions
  POST /api/invite/{event_id}/rsvp         — open-mode self-registration → QR
  GET  /api/invite/link/{rsvp_token}       — public event page by share token
  POST /api/invite/link/{rsvp_token}/rsvp  — open-mode self-registration by token
  GET  /api/invite/token/{invite_token}    — personalised (closed-mode) page
  POST /api/invite/token/{invite_token}/rsvp — invited guest confirms / declines
"""
from ..services.guest_identity import guest_token_matches
import logging
import re
import uuid
from urllib.parse import urlsplit
from datetime import datetime

from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException, Request, Response
from pydantic import BaseModel, Field, EmailStr, TypeAdapter
from sqlalchemy import func, select, or_
from sqlalchemy.ext.asyncio import AsyncSession

from ..config import settings
from ..database import get_db
from ..models import Event, Guest, RSVPAnswer, RSVPQuestion, SeatingTable, Shipment, GuestShipment, TableGroup, TableGroupTable, TicketType, ScanEvent, Zone
from ..schemas import (
    GuestAppPartyOut,
    GuestHubRecoveryRequest, GuestHubRecoveryResponse,
    InviteGuestPrefill, InvitePageOut, InviteTokenPageOut,
    InviteShippingOut, InviteShipmentNeed, ShippingAddressUpdate,
    RSVPConfirm, RSVPSubmit, RSVPTokenSubmit,
    PendingGuardianConfirmation, GuardianConfirmRequest,
    GuardianSearchResult, GuardianAddRequest, MyJunior, MyJuniorGuardian,
    MyJuniorsOut, MyPartyMember,
)
from ..services.public_event_policy import require_public_invitation
from .access import _entry_is_usable
from services import messaging
from services.credit_ledger import send_with_credit_ledger
from services.email_service import send_invite_email
from ..template_resolve import load_overrides
from .guests import _normalize_phone
from ..entitlements import assert_within_guest_cap, can_use_paid_channels, last_credit_ledger_id, reserve_message_credit
from ..services.festiome_outbox import queue_guest_sync
from ..services.webhook_outbox import queue_webhook_event
from ..services.guesthub_recovery import allow_recovery, send_recovery_email, RECOVERY_MESSAGE

logger = logging.getLogger(__name__)

router = APIRouter()


# ── Helpers ───────────────────────────────────────────────────────────────────

async def _get_public_event(event_id: str, db: AsyncSession) -> Event:
    event = await db.get(Event, event_id)
    if not event:
        raise HTTPException(404, "Event not found")
    await require_public_invitation(event, db)
    return event


async def _get_public_event_by_rsvp_token(rsvp_token: str, db: AsyncSession) -> Event:
    event = (await db.execute(
        select(Event).where(Event.rsvp_token == rsvp_token).limit(1)
    )).scalar_one_or_none()
    if not event:
        raise HTTPException(404, "RSVP link not found")
    await require_public_invitation(event, db)
    return event


# Statuses that hold (or may still be granted) a real spot against capacity.
# "declined" freed their spot; "waitlisted" never held one — both are excluded
# so a decline/removal actually reopens capacity for promotion/new RSVPs.
_ACTIVE_RSVP_STATUSES = ("invited", "confirmed", "pending", "maybe")


async def _rsvp_count(event_id: str, db: AsyncSession) -> int:
    return await db.scalar(
        select(func.count()).where(
            Guest.event_id == event_id,
            Guest.rsvp_status.in_(_ACTIVE_RSVP_STATUSES),
        )
    ) or 0


def _deadline_passed(event: Event) -> bool:
    return event.rsvp_deadline is not None and datetime.utcnow() >= event.rsvp_deadline


async def _require_questions_answered(
    event_id: str, answers: dict[str, str], db: AsyncSession
) -> None:
    """Reject the submission if any required question is missing/blank.
    For boolean questions either 'yes' or 'no' counts as answered.
    A question with depends_on_question_id set is only enforced when the
    referenced question's submitted answer equals depends_on_value —
    matches the conditional show/hide on the public form."""
    from ..services.registration_requirements import require_acknowledgements
    await require_acknowledgements(event_id, answers, db)
    required = (await db.execute(
        select(RSVPQuestion).where(
            RSVPQuestion.event_id == event_id,
            RSVPQuestion.is_required.is_(True),
        )
    )).scalars().all()
    for q in required:
        if q.depends_on_question_id and (answers.get(q.depends_on_question_id) or "") != (q.depends_on_value or ""):
            continue
        if not (answers.get(q.id) or "").strip():
            raise HTTPException(422, f"Please answer: {q.question}")


async def _save_answers(
    guest_id: str, event_id: str, answers: dict[str, str], db: AsyncSession,
    *, replace: bool = False,
) -> None:
    """Persist answers, ignoring question IDs not belonging to this event.
    When replace=True, existing answers for the guest are cleared first
    (used when a guest re-submits via their personalised link)."""
    if replace:
        existing = (await db.execute(
            select(RSVPAnswer).where(RSVPAnswer.guest_id == guest_id)
        )).scalars().all()
        for a in existing:
            await db.delete(a)
    if not answers:
        return
    valid = set((await db.execute(
        select(RSVPQuestion.id).where(
            RSVPQuestion.event_id == event_id,
            RSVPQuestion.id.in_(list(answers.keys())),
        )
    )).scalars().all())
    for qid, ans in answers.items():
        if qid in valid:
            db.add(RSVPAnswer(guest_id=guest_id, question_id=qid, answer=ans))


async def _pre_shipments(event: Event, db: AsyncSession) -> list[Shipment]:
    """Auto-add pre-event shipments for a logistics-enabled event. These drive
    shipping-address + size collection on the public RSVP page. Curated
    shipments (auto_add=False) are excluded so they stay admin-managed."""
    if not event.logistics_enabled:
        return []
    return list((await db.execute(
        select(Shipment)
        .where(
            Shipment.event_id == event.id,
            Shipment.phase == "pre",
            Shipment.auto_add.is_(True),
        )
        .order_by(Shipment.created_at)
    )).scalars().all())


async def _invite_shipping(event: Event, db: AsyncSession) -> InviteShippingOut | None:
    shipments = await _pre_shipments(event, db)
    if not shipments:
        return None
    import json as _json
    needs = []
    for s in shipments:
        opts = None
        if s.size_options:
            try:
                opts = _json.loads(s.size_options)
            except Exception:
                opts = None
        needs.append(InviteShipmentNeed(
            shipment_id=s.id, name=s.name,
            collect_size=s.collect_size, size_options=opts,
        ))
    return InviteShippingOut(collect_address=True, shipments=needs)


async def _save_shipping(
    guest: Guest, event: Event,
    shipping_address: ShippingAddressUpdate | None,
    sizes: dict[str, str], db: AsyncSession,
) -> None:
    """Persist a guest's shipping address and ensure a GuestShipment line exists
    on each pre-event shipment (with their chosen size). No-op without logistics."""
    shipments = await _pre_shipments(event, db)
    if not shipments:
        return
    if shipping_address is not None:
        for k, v in shipping_address.model_dump(exclude_unset=True).items():
            setattr(guest, k, (v.strip() if isinstance(v, str) else v) or None)
    valid_ids = {s.id for s in shipments}
    for s in shipments:
        chosen = (sizes.get(s.id) or "").strip() or None
        line = await db.scalar(
            select(GuestShipment).where(
                GuestShipment.shipment_id == s.id, GuestShipment.guest_id == guest.id
            )
        )
        if line:
            if chosen:
                line.size = chosen
        else:
            db.add(GuestShipment(shipment_id=s.id, guest_id=guest.id, size=chosen))


def _public_organizer_phones(preferences):
    """Expose explicitly public numbers, never account or billing contacts."""
    values = preferences.get("public_organizer_phones", []) if isinstance(preferences, dict) else []
    if not isinstance(values, list):
        return []
    return list(dict.fromkeys(value for value in values if isinstance(value, str) and re.fullmatch(r"\+[1-9]\d{7,14}", value)))[:5]


def _external_registration_url(event):
    preferences = event.setup_preferences or {}
    value = preferences.get("external_registration_url") if isinstance(preferences, dict) else None
    if not isinstance(value, str) or len(value) > 2000 or any(ord(c) < 32 for c in value) or "\\" in value:
        return None
    try:
        parsed = urlsplit(value)
        return value if parsed.scheme in {"https", "http"} and parsed.hostname and not parsed.username and not parsed.password else None
    except ValueError:
        return None


async def _invite_page_out(event: Event, db: AsyncSession) -> InvitePageOut:
    questions = (await db.execute(
        select(RSVPQuestion)
        .where(RSVPQuestion.event_id == event.id)
        .order_by(RSVPQuestion.sort_order)
    )).scalars().all()
    from ..services.capacity_waitlist import confirmed_count,enabled
    count = await confirmed_count(db,event) if event.invite_mode=='closed' and enabled(event) else await _rsvp_count(event.id, db)
    from ..services.registration_requirements import public_acknowledgements
    return InvitePageOut(
        registration_requirements=public_acknowledgements(event),
        registration_profile="adult_learning" if (event.setup_preferences or {}).get("learning_series") else None,
        self_checkin_enabled=event.self_checkin_enabled, event_code=event.event_code,
        id=event.id,
        external_website_url=event.external_website_url,
        external_registration_url=_external_registration_url(event),
        organizer_phones=_public_organizer_phones(event.setup_preferences),
        name=event.name,
        couples_name=event.couples_name,
        event_type=event.event_type,
        event_date=event.event_date,
        event_end_date=event.event_end_date,
        timezone=event.timezone,
        description=event.description,
        venue_name=event.venue_name,
        venue_address=event.venue_address,
        hotel_name=event.hotel_name,
        hotel_address=event.hotel_address,
        admission_note=event.admission_note,
        rsvp_token=event.rsvp_token,
        invite_theme=event.invite_theme,
        invite_message=event.invite_message,
        invite_cover_image=event.invite_cover_image,
        logo_url=event.logo_url,
        rsvp_enabled=event.rsvp_enabled and event.status == "active",
        experience_enabled=event.experience_enabled,
        live_program_enabled=event.live_program_enabled,
        festiome_addon_enabled=event.festiome_addon_enabled,
        festiome_enabled=event.festiome_enabled,
        engagement_enabled=event.engagement_enabled,
        guest_hub_v2=settings.guest_hub_v2,
        guest_hub_layout=event.guest_hub_layout,
        rsvp_landing_layout=event.rsvp_landing_layout,
        rsvp_collect_phone=event.rsvp_collect_phone,
        rsvp_collect_email=event.rsvp_collect_email,
        rsvp_allow_duplicate_emails=event.rsvp_allow_duplicate_emails,
        rsvp_capacity=event.rsvp_capacity,
        rsvp_waitlist_enabled=enabled(event),
        invite_mode=event.invite_mode,
        rsvp_deadline=event.rsvp_deadline,
        event_time_tbd=event.event_time_tbd,
        rsvp_require_approval=event.rsvp_require_approval,
        rsvp_multi_invitee_enabled=event.rsvp_multi_invitee_enabled,
        rsvp_multi_invitee_limit=event.rsvp_multi_invitee_limit,
        rsvp_multi_invitee_limit_rules=event.rsvp_multi_invitee_limit_rules,
        rsvp_invitee_type_options=event.rsvp_invitee_type_options,
        rsvp_invitee_age_options=event.rsvp_invitee_age_options,
        rsvp_count=count,
        deadline_passed=_deadline_passed(event),
        questions=list(questions),
        shipping=await _invite_shipping(event, db),
        registry_enabled=event.registry_enabled,
        registry_token=event.registry_token,
        junior_guardian_handoff_enabled=event.junior_guardian_handoff_enabled,
        guardian_designation_scope=event.guardian_designation_scope or "party",
        speaker_enabled=event.speaker_enabled,
        speaker_token=event.speaker_token,
        speaker_show_before_rsvp=event.speaker_show_before_rsvp,
        partner_enabled=event.partner_enabled,
        partner_token=event.partner_token,
        seating_term=event.seating_term,
        seat_term=event.seat_term,
    )


async def _send_rsvp_invite(
    background_tasks: BackgroundTasks,
    event: Event,
    guest: Guest,
    db: AsyncSession,
    overrides: dict | None = None,
) -> None:
    """Fan out invite notifications across the channels enabled on this event.
    SMS/WhatsApp require a paid event and consume one message credit each;
    email is always allowed. Caller must commit to persist credit decrements."""
    messaging.set_event_context(event.id)
    ticket_url = f"{event.checkin_base_url.rstrip('/')}/scan/{guest.qr_token}"
    hub_url = (
        f"{event.checkin_base_url.rstrip('/')}/r/{guest.invite_token}#guest-hub"
        if guest.invite_token else None
    )
    paid_channels = can_use_paid_channels(event)
    ov = (overrides or {}).get("ticket_qr")

    if event.notify_email and guest.email:
        background_tasks.add_task(
            send_invite_email,
            {"first_name": guest.first_name, "last_name": guest.last_name,
             "email": guest.email, "qr_token": guest.qr_token, "event_id": event.id,
             "guest_id": guest.id, "message_kind": "invitation"},
            event.name, event.couples_name, event.checkin_base_url,
            event.event_date,
            event.seating_enabled, event.menu_enabled, event.partner_pairing_enabled,
            ov.subject if ov else None, ov.email_body if ov else None,
            event.venue_name, event.venue_address, event.admission_note,
            event.invite_cover_image,
            hub_url=hub_url,
            event_timezone=event.timezone,
            event_end_date=event.event_end_date,
        )

    if paid_channels and event.notify_sms and guest.phone and guest.sms_consent and await reserve_message_credit(event, "sms", db=db):
        background_tasks.add_task(
            send_with_credit_ledger,
            last_credit_ledger_id(event),
            messaging.send_invite_sms,
            phone=guest.phone, first_name=guest.first_name,
            event_name=event.name, ticket_url=ticket_url,
            event_date=event.event_date, event_timezone=event.timezone,
        )

    if paid_channels and event.notify_whatsapp and guest.phone and guest.whatsapp_consent and await reserve_message_credit(event, "whatsapp", db=db):
        background_tasks.add_task(
            send_with_credit_ledger,
            last_credit_ledger_id(event),
            messaging.send_invite_whatsapp,
            phone=guest.phone, first_name=guest.first_name,
            event_name=event.name, ticket_url=ticket_url,
            event_date=event.event_date, event_timezone=event.timezone,
        )


def _split_invitee_name(full_name: str, first_name: str = "", last_name: str = "") -> tuple[str, str]:
    first = (first_name or "").strip()
    last = (last_name or "").strip()
    if first or last:
        return first or full_name.strip(), last
    parts = [p for p in (full_name or "").strip().split() if p]
    if not parts:
        return "", ""
    if len(parts) == 1:
        return parts[0], ""
    return parts[0], " ".join(parts[1:])


def _type_key(value: str | None) -> str:
    return (value or "").strip().lower()


def _category_seating_entry(event: Event, category: str | None, answers: dict[str, str]) -> dict | None:
    """Resolve the {"submitter": bucket, "invitee": bucket} seating rule for the
    submitter's selected invitation category. Matches the resolved category first,
    then falls back to any RSVP answer value that names a configured category —
    so it honours whatever the submitter actually selected on the RSVP page."""
    rules = event.rsvp_category_seating_rules or {}
    if not rules:
        return None
    if category:
        wanted = _type_key(category)
        for key, entry in rules.items():
            if _type_key(key) == wanted and isinstance(entry, dict):
                return entry
    answer_keys = {_type_key(a) for a in (answers or {}).values()}
    for key, entry in rules.items():
        if _type_key(key) in answer_keys and isinstance(entry, dict):
            return entry
    return None


async def _table_in_bucket(event_id: str, bucket: str | None, db: AsyncSession) -> str | None:
    """Pick a specific table for a category bucket (matches SeatingTable.category).
    Returns the first table in the bucket (by sort_order, name) that still has a
    free seat, so multiple guests distribute across the bucket's tables; if every
    table in the bucket is full, pins to the first anyway so the mapping is still
    honoured. Only pins table_id — check-in seats the guest within that table."""
    key = _type_key(bucket)
    if not key:
        return None
    tables = (await db.execute(
        select(SeatingTable)
        .where(SeatingTable.event_id == event_id, func.lower(SeatingTable.category) == key)
        .order_by(SeatingTable.sort_order, SeatingTable.name)
    )).scalars().all()
    if not tables:
        return None
    for table in tables:
        used = await db.scalar(select(func.count(Guest.id)).where(Guest.table_id == table.id)) or 0
        if used < table.capacity:
            return table.id
    return tables[0].id


async def _group_for_bucket(event_id: str, bucket: str | None, db: AsyncSession) -> str | None:
    """Resolve a category seating bucket to its table group.

    Category rules describe table categories because that predates table
    groups. New RSVPs should retain only the owning group, allowing check-in to
    fill the group's first table before advancing to the next.
    """
    key = _type_key(bucket)
    if not key:
        return None

    # Prefer an exact group-name match.
    exact = await db.scalar(
        select(TableGroup)
        .where(TableGroup.event_id == event_id, func.lower(TableGroup.name) == key)
        .limit(1)
    )
    if exact:
        return exact.id

    # Otherwise resolve through any table in the group carrying that category
    # (e.g. "Haflah Parents2" belongs to the "Haflah Parents" group).
    group = await db.scalar(
        select(TableGroup)
        .join(TableGroupTable, TableGroupTable.table_group_id == TableGroup.id)
        .join(SeatingTable, SeatingTable.id == TableGroupTable.table_id)
        .where(
            TableGroup.event_id == event_id,
            func.lower(SeatingTable.category) == key,
        )
        .order_by(TableGroup.sort_order, TableGroup.name)
        .limit(1)
    )
    return group.id if group else None


async def _default_group_for_invitee(event_id: str, guest_type: str | None, db: AsyncSession) -> str | None:
    key = _type_key(guest_type)
    wanted = "FAMILY"
    if any(term in key for term in ("vip", "dignitary", "honour", "honor", "chairman", "guest of honour", "guest of honor")):
        wanted = "VIP"
    elif any(term in key for term in ("teacher", "staff", "school", "official", "volunteer")):
        wanted = "STAFF"
    group = await db.scalar(
        select(TableGroup)
        .where(TableGroup.event_id == event_id, func.lower(TableGroup.tag) == wanted.lower())
        .limit(1)
    )
    return group.id if group else None


async def _ticket_type_for_invitee(event_id: str, guest_type: str | None, db: AsyncSession) -> str | None:
    key = _type_key(guest_type)
    desired = "Invited Guest"
    if any(term in key for term in ("vip", "dignitary", "honour", "honor", "chairman", "guest of honour", "guest of honor")):
        desired = "VIP/Dignitary"
    elif any(term in key for term in ("teacher", "staff", "school", "official", "volunteer")):
        desired = "School/Staff"
    elif "parent" in key or "guardian" in key:
        desired = "Parent/Guardian"
    ticket = await db.scalar(
        select(TicketType)
        .where(TicketType.event_id == event_id, func.lower(TicketType.name) == desired.lower())
        .limit(1)
    )
    return ticket.id if ticket else None


async def _multi_invitee_limit_for_submission(
    event: Event,
    answers: dict[str, str],
    db: AsyncSession,
) -> tuple[int, str | None]:
    default_raw_limit = event.rsvp_multi_invitee_limit if event.rsvp_multi_invitee_limit is not None else 10
    default_limit = max(0, min(int(default_raw_limit), 100))
    rules = event.rsvp_multi_invitee_limit_rules or {}
    if not rules:
        return default_limit, None

    question_ids = list(answers.keys())
    if not question_ids:
        return default_limit, None
    answered_questions = (await db.execute(
        select(RSVPQuestion.id, RSVPQuestion.question).where(
            RSVPQuestion.event_id == event.id,
            RSVPQuestion.id.in_(question_ids),
        )
    )).all()

    candidates: list[str] = []
    for qid, question in answered_questions:
        label = (question or "").strip()
        answer = (answers.get(qid) or "").strip()
        if answer:
            candidates.extend([answer, f"{label}: {answer}"])

    normalized_rules = {
        _type_key(label): max(0, min(int(limit or 0), 100))
        for label, limit in rules.items()
        if str(label or "").strip()
    }
    for candidate in candidates:
        limit = normalized_rules.get(_type_key(candidate))
        if limit is not None:
            return limit, candidate

    return default_limit, None


async def _submit_multi_invitee_rsvp(
    event: Event,
    data: RSVPSubmit,
    background_tasks: BackgroundTasks,
    db: AsyncSession,
) -> RSVPConfirm:
    limit, matched_limit_rule = await _multi_invitee_limit_for_submission(event, data.answers, db)
    if matched_limit_rule and "guest" in _type_key(matched_limit_rule) and any(term in _type_key(matched_limit_rule) for term in ("individual", "single")):
        limit = 0
    raw_invitees = [i for i in (data.invitees or []) if (i.full_name or i.first_name or i.last_name or i.email or i.phone)]
    if len(raw_invitees) > limit:
        suffix = f" for {matched_limit_rule}" if matched_limit_rule else " per submission"
        if limit <= 0:
            raise HTTPException(422, f"This RSVP accepts the submitter only{suffix}.")
        raise HTTPException(422, f"This RSVP accepts the submitter plus up to {limit} invited guest{'s' if limit != 1 else ''}{suffix}.")

    await _require_questions_answered(event.id, data.answers, db)

    count = await _rsvp_count(event.id, db)
    total_new_guests = 1 + len(raw_invitees)
    # If the whole party doesn't fit in the remaining capacity, waitlist the
    # entire submission together rather than splitting the party across
    # confirmed/waitlisted status.
    is_waitlisted = event.rsvp_capacity is not None and count + total_new_guests > event.rsvp_capacity
    assert_within_guest_cap(event, count, adding=total_new_guests)

    submitter_email = data.email.lower().strip() if data.email else None
    if event.rsvp_collect_email and event.rsvp_email_required and not submitter_email:
        raise HTTPException(422, "Submitter email is required.")
    submitter_phone = None
    if data.phone and data.phone.strip():
        submitter_phone = _normalize_phone(data.phone.strip())
        if submitter_phone is None:
            raise HTTPException(422, "Submitter phone format not recognised.")
    elif event.rsvp_collect_phone and event.rsvp_phone_required:
        raise HTTPException(422, "Submitter phone is required.")

    normalized_invitees = []
    dup_filters = []
    seen_contacts: set[str] = set()
    if submitter_email and not event.rsvp_allow_duplicate_emails:
        seen_contacts.add(submitter_email)
        dup_filters.append(Guest.email == submitter_email)
    if submitter_phone:
        seen_contacts.add(submitter_phone)
        dup_filters.append(Guest.phone == submitter_phone)
    for invitee in raw_invitees:
        first, last = _split_invitee_name(invitee.full_name, invitee.first_name, invitee.last_name)
        if not first.strip():
            raise HTTPException(422, "Every invitee needs a name.")
        # Additional invited guests: email/phone are required only when the event
        # both collects the field AND marks it required for invitees (defaults off,
        # since the submitter is the point of contact). Phone is format-checked
        # whenever provided. A guest_type listed in rsvp_invitee_contact_exempt_types
        # (e.g. "Child") is exempt from both required checks even when generally on.
        invitee_guest_type = (invitee.guest_type or "").strip() or "Invited Guest"
        contact_exempt = invitee_guest_type in (event.rsvp_invitee_contact_exempt_types or [])
        email = invitee.email.lower().strip() if invitee.email else None
        if event.rsvp_collect_email and event.rsvp_invitee_email_required and not contact_exempt and not email:
            raise HTTPException(422, f"Email is required for {first} {last}".strip())
        phone = None
        if invitee.phone and invitee.phone.strip():
            phone = _normalize_phone(invitee.phone.strip())
            if phone is None:
                raise HTTPException(422, f"Phone format not recognised for {first} {last}".strip())
        elif event.rsvp_collect_phone and event.rsvp_invitee_phone_required and not contact_exempt:
            raise HTTPException(422, f"Phone is required for {first} {last}".strip())
        contact_keys = []
        if email and not event.rsvp_allow_duplicate_emails:
            contact_keys.append(email)
        if phone:
            contact_keys.append(phone)
        for contact_key in contact_keys:
            if contact_key in seen_contacts:
                raise HTTPException(409, f"Duplicate invitee contact: {contact_key}")
            seen_contacts.add(contact_key)
        if email and not event.rsvp_allow_duplicate_emails:
            dup_filters.append(Guest.email == email)
        if phone:
            dup_filters.append(Guest.phone == phone)
        normalized_invitees.append((invitee, first.strip(), last.strip(), email, phone))

    if dup_filters:
        existing = (await db.execute(
            select(Guest.email, Guest.phone)
            .where(Guest.event_id == event.id, or_(*dup_filters))
            .limit(1)
        )).first()
        if existing:
            raise HTTPException(409, "One or more invitees already exists on this event.")

    needs_approval = event.rsvp_require_approval
    now = datetime.utcnow()
    if is_waitlisted:
        new_guest_status = "waitlisted"
    elif needs_approval:
        new_guest_status = "pending"
    else:
        new_guest_status = "confirmed"
    submitter_name = f"{data.first_name.strip()} {data.last_name.strip()}".strip()
    submitter_guest_type = (matched_limit_rule or "Main invited guest").strip()
    submitter_group_id = await _default_group_for_invitee(event.id, submitter_guest_type, db)
    submitter_ticket_type_id = await _ticket_type_for_invitee(event.id, submitter_guest_type, db)
    submitter_is_vip = any(term in _type_key(submitter_guest_type) for term in ("vip", "dignitary", "honour", "honor", "chairman"))
    # Category → table seating: the submitter's selected invitation category maps
    # to a submitter table bucket and an invitee table bucket (SeatingTable.category).
    seating_entry = _category_seating_entry(event, matched_limit_rule, data.answers)
    submitter_bucket_group_id = await _group_for_bucket(
        event.id, (seating_entry or {}).get("submitter"), db
    )
    if submitter_bucket_group_id:
        submitter_group_id = submitter_bucket_group_id
    created: list[Guest] = []

    submitter_guest = Guest(
        is_test=data.is_test or event.is_test is True,
        event_id=event.id,
        first_name=data.first_name.strip(),
        last_name=data.last_name.strip(),
        email=submitter_email,
        phone=submitter_phone,
        sms_consent=bool(data.sms_consent and submitter_phone),
        whatsapp_consent=bool(data.whatsapp_consent and submitter_phone),
        invite_token=str(uuid.uuid4()),
        qr_generated_at=now if new_guest_status == "confirmed" else None,
        invite_sent_at=now if new_guest_status == "confirmed" else None,
        rsvp_status=new_guest_status,
        rsvp_responded_at=now,
        waitlisted_at=now if is_waitlisted else None,
        assigned_table_group_id=submitter_group_id,
        table_id=None,
        ticket_type_id=submitter_ticket_type_id,
        is_vip=submitter_is_vip,
        rsvp_guest_type=submitter_guest_type,
        rsvp_relationship="Self",
    )
    db.add(submitter_guest)
    await db.flush()
    submitter_guest.rsvp_submitter_guest_id = submitter_guest.id
    await _save_answers(submitter_guest.id, event.id, data.answers, db)
    created.append(submitter_guest)

    for invitee, first, last, email, phone in normalized_invitees:
        guest_type = (invitee.guest_type or "").strip() or "Invited Guest"
        group_id = await _default_group_for_invitee(event.id, guest_type, db)
        ticket_type_id = await _ticket_type_for_invitee(event.id, guest_type, db)
        is_vip = any(term in _type_key(guest_type) for term in ("vip", "dignitary", "honour", "honor", "chairman"))
        # Invited guests go to the invitee bucket of the SUBMITTER's category.
        invitee_bucket_group_id = await _group_for_bucket(
            event.id, (seating_entry or {}).get("invitee"), db
        )
        if invitee_bucket_group_id:
            group_id = invitee_bucket_group_id
        guest = Guest(
            is_test=data.is_test or event.is_test is True,
            event_id=event.id,
            first_name=first,
            last_name=last,
            email=email,
            phone=phone,
            sms_consent=False,
            whatsapp_consent=False,
            invite_token=str(uuid.uuid4()),
            qr_generated_at=now if new_guest_status == "confirmed" else None,
            invite_sent_at=now if new_guest_status == "confirmed" else None,
            rsvp_status=new_guest_status,
            rsvp_responded_at=now,
            waitlisted_at=now if is_waitlisted else None,
            assigned_table_group_id=group_id,
            table_id=None,
            ticket_type_id=ticket_type_id,
            is_vip=is_vip,
            rsvp_submitter_guest_id=submitter_guest.id,
            rsvp_submitter_name=submitter_name or None,
            rsvp_submitter_email=submitter_email,
            rsvp_submitter_phone=submitter_phone,
            rsvp_relationship=(invitee.relationship or "").strip() or None,
            rsvp_guest_type=guest_type,
            is_junior=invitee.is_junior or guest_type.strip().casefold() in {"child", "junior", "minor"},
            rsvp_notes=" | ".join(filter(None, [
                f"Age group: {(invitee.age_group or '').strip()}" if (invitee.age_group or "").strip() else None,
                (invitee.notes or "").strip() or None,
            ])) or None,
        )
        db.add(guest)
        await db.flush()
        await _save_answers(guest.id, event.id, data.answers, db)
        created.append(guest)

    # Guardian pickup authorization: opt-in, party-only (never an external or
    # admin-only guest — pickup_authorized_by_invitee_indices only ever refers
    # to someone else in THIS submission). A no-op dict merge for every event
    # not using the feature, and never drops other children's existing entries.
    if event.junior_guardian_handoff_enabled:
        guardian_updates: dict[str, list[dict]] = dict(event.guardian_authorizations or {})
        confirmed_iso = now.isoformat()
        for i, (invitee, *_rest) in enumerate(normalized_invitees):
            if not invitee.is_junior:
                continue
            child_guest = created[1 + i]
            entries = list(guardian_updates.get(child_guest.id, []))
            # The submitter is always auto-authorized & auto-confirmed for
            # their own invitees — they're the one submitting this RSVP.
            entries.append({
                "guardian_guest_id": submitter_guest.id,
                "relationship": (invitee.relationship or "Parent/Guardian").strip() or "Parent/Guardian",
                "source": "rsvp_submitter",
                "confirmed_at": confirmed_iso,
            })
            for ref_index in sorted(set(invitee.pickup_authorized_by_invitee_indices or [])):
                if ref_index == i or not (0 <= ref_index < len(normalized_invitees)):
                    continue  # ignore self-reference / out-of-range, best-effort
                guardian_guest = created[1 + ref_index]
                entries.append({
                    "guardian_guest_id": guardian_guest.id,
                    "relationship": "Authorized guardian",
                    "source": "rsvp_other",
                    "confirmed_at": None,  # requires their own confirm before usable
                })
            guardian_updates[child_guest.id] = entries
        event.guardian_authorizations = guardian_updates

    for created_guest in created:
        queue_guest_sync(db, created_guest, event=event)
        from ..services.marketing_client import capture_event_outcome
        await capture_event_outcome(db, event, "rsvp_received", created_guest.id, use_case="rsvp", guest=created_guest)
    await db.commit()
    overrides = await load_overrides(event.id, db)
    guest_count_text = (
        f"{submitter_guest.first_name} plus {len(raw_invitees)} invited guest{'s' if len(raw_invitees) != 1 else ''}"
        if raw_invitees
        else submitter_guest.first_name
    )
    if is_waitlisted:
        if event.notify_rsvp_responses:
            from .guests import dispatch_simple_notice
            for guest in created:
                await dispatch_simple_notice(background_tasks, event, guest, db, "waitlisted", overrides)
            await db.commit()
        return RSVPConfirm(
            id=created[0].id,
            qr_token=created[0].qr_token,
            invite_token=created[0].invite_token,
            first_name=submitter_guest.first_name,
            last_name=submitter_guest.last_name,
            rsvp_status="waitlisted",
            message=f"This event doesn't have enough remaining spots for {guest_count_text} — you've been added to the waitlist together.",
        )

    if needs_approval:
        if event.notify_rsvp_responses:
            from .guests import dispatch_simple_notice
            for guest in created:
                await dispatch_simple_notice(background_tasks, event, guest, db, "approval_pending", overrides)
            await db.commit()
        return RSVPConfirm(
            id=created[0].id,
            qr_token=created[0].qr_token,
            invite_token=created[0].invite_token,
            first_name=submitter_guest.first_name,
            last_name=submitter_guest.last_name,
            rsvp_status="pending",
            message=f"RSVP received for {guest_count_text}. The host will review and issue QR passes after approval.",
        )

    for guest in created:
        await db.refresh(guest)
        if event.notify_rsvp_responses:
            from .guests import dispatch_simple_notice
            await dispatch_simple_notice(background_tasks, event, guest, db, "rsvp_confirmation", overrides)
        await _send_rsvp_invite(background_tasks, event, guest, db, overrides)
    await db.commit()
    return RSVPConfirm(
        id=created[0].id,
        qr_token=created[0].qr_token,
        invite_token=created[0].invite_token,
        first_name=submitter_guest.first_name,
        last_name=submitter_guest.last_name,
        rsvp_status="confirmed",
        message=f"RSVP confirmed for {guest_count_text}. QR passes have been issued.",
    )


# ── Routes ────────────────────────────────────────────────────────────────────

@router.post("/{event_id}/recover", response_model=GuestHubRecoveryResponse, status_code=202)
async def recover_guesthub(
    event_id: str, data: GuestHubRecoveryRequest, request: Request,
    background_tasks: BackgroundTasks, response: Response,
    db: AsyncSession = Depends(get_db),
):
    await _get_public_event(event_id, db)
    if await allow_recovery(request, event_id, str(data.email)):
        background_tasks.add_task(send_recovery_email, event_id, data)
    response.headers["Cache-Control"] = "no-store"
    return GuestHubRecoveryResponse(message=RECOVERY_MESSAGE)


class InvitationContactRequest(BaseModel):
    contact: str = Field(min_length=3, max_length=255)


async def _resend_matched_invitation(event_id: str, contact: str, channel: str) -> None:
    """Only deliver to a saved contact. Never return bearer credentials publicly."""
    from ..database import AsyncSessionLocal
    from ..services.public_event_policy import event_communications_blocked
    from ..channels import messaging_channel_blocked
    from services.email_service import send_simple_email
    from html import escape
    try:
        async with AsyncSessionLocal() as db:
            event = await db.get(Event, event_id)
            if not event or event.invite_mode != "closed" or event.status != "active" or not event.rsvp_enabled or _deadline_passed(event):
                return
            if await event_communications_blocked(event, db):
                return
            if channel == "email":
                match = func.lower(func.trim(Guest.email)) == contact
            else:
                # Current imports use E.164; retain common historical US storage.
                variants = [contact, contact.lstrip("+")]
                if contact.startswith("+1") and len(contact) == 12:
                    variants.append(contact[2:])
                match = Guest.phone.in_(variants)
            guests = (await db.scalars(select(Guest).where(
                Guest.event_id == event_id, match,
                Guest.rsvp_status.in_(("invited", "confirmed", "declined", "maybe", "pending")),
            ).order_by(Guest.id).limit(6))).all()
            if not guests or len(guests) > 5:
                return
            if messaging_channel_blocked(event, channel):
                return
            base = urlsplit((settings.public_base_url or event.checkin_base_url or "").strip())
            if base.scheme not in ("http", "https") or not base.netloc or base.username or base.password:
                return
            origin = f"{base.scheme}://{base.netloc}"
            tasks = BackgroundTasks()
            messaging.set_event_context(event.id)
            for guest in guests:
                if not guest.invite_token:
                    guest.invite_token = str(uuid.uuid4())
                url = f"{origin}/r/{guest.invite_token}"
                # Requested access does not change broadcast consent or switches.
                if channel == "email":
                    tasks.add_task(send_simple_email, to_email=guest.email.strip(),
                        subject=f"Your registration link: {' '.join(event.name.splitlines())}",
                        html_body=f'<h2>{escape(event.name)}</h2><p>Continue with your personal invitation.</p><p><a href="{escape(url, quote=True)}">Open my registration</a></p><p>Keep this link private. If you did not request it, you can ignore this message.</p>',
                        event_id=event.id, guest_id=guest.id, message_kind="invitation_access")
                elif can_use_paid_channels(event) and await reserve_message_credit(event, "sms", db=db, guest_id=guest.id):
                    tasks.add_task(send_with_credit_ledger, last_credit_ledger_id(event),
                        messaging.send_custom_sms, phone=guest.phone,
                        body=f"Your requested registration link for {event.name}: {url} Keep this link private.")
            await db.commit()
            await tasks()
    except Exception:
        logger.error("Invitation access request could not complete for event %s", event_id)


@router.post("/{event_id}/invitation-access", status_code=202)
async def request_invitation_access(
    event_id: str, data: InvitationContactRequest, request: Request,
    background_tasks: BackgroundTasks, response: Response,
    db: AsyncSession = Depends(get_db),
):
    event = await _get_public_event(event_id, db)
    if event.invite_mode != "closed" or event.status != "active" or not event.rsvp_enabled or _deadline_passed(event):
        raise HTTPException(409, "Invitation registration is not open for this event.")
    raw = data.contact.strip()
    if "@" in raw:
        try:
            contact = str(TypeAdapter(EmailStr).validate_python(raw)).lower()
        except ValueError:
            raise HTTPException(422, "Enter a valid email address or phone number.")
        channel = "email"
    else:
        contact = _normalize_phone(raw)
        if not contact:
            raise HTTPException(422, "Enter a valid email address or phone number, including its country code.")
        channel = "sms"
    response.headers["Cache-Control"] = "no-store"
    if await allow_recovery(request, event_id, contact):
        background_tasks.add_task(_resend_matched_invitation, event_id, contact, channel)
    return {"message": "If this contact is on the invitation list and delivery is available, your personal registration link will be sent there. Check your messages or inbox, including spam. If it does not arrive, contact the organizer."}


@router.get("/{event_id}", response_model=InvitePageOut)
async def get_invite_page(event_id: str, db: AsyncSession = Depends(get_db)):
    """Return the public event page — theme, copy, questions, capacity status."""
    event = await _get_public_event(event_id, db)
    return await _invite_page_out(event, db)


@router.get("/link/{rsvp_token}", response_model=InvitePageOut)
async def get_invite_page_by_link(rsvp_token: str, db: AsyncSession = Depends(get_db)):
    """Return the public event page through the unguessable RSVP share link."""
    event = await _get_public_event_by_rsvp_token(rsvp_token, db)
    return await _invite_page_out(event, db)


@router.get("/link/{rsvp_token}/availability")
async def registration_availability(rsvp_token: str, response: Response, db: AsyncSession = Depends(get_db)):
    """Opt-in public totals only; this grants no registration or guest access."""
    event = await _get_public_event_by_rsvp_token(rsvp_token, db)
    if (event.setup_preferences or {}).get('public_registration_availability') is not True:
        raise HTTPException(404, 'Registration availability is not published')
    confirmed = await db.scalar(select(func.count()).select_from(Guest).where(
        Guest.event_id == event.id, Guest.rsvp_status == 'confirmed')) or 0
    response.headers['Cache-Control'] = 'no-store, max-age=0'
    return {'capacity': event.rsvp_capacity, 'confirmed': confirmed,
            'remaining': max(0, event.rsvp_capacity - confirmed) if event.rsvp_capacity is not None else None,
            'registration_open': bool(event.rsvp_enabled and event.status == 'active' and not _deadline_passed(event)),
            **({'waitlist_enabled':True} if (event.setup_preferences or {}).get('capacity_waitlist_enabled') is True else {})}


@router.post("/{event_id}/rsvp", response_model=RSVPConfirm, status_code=201)
async def submit_rsvp(
    event_id: str,
    data: RSVPSubmit,
    background_tasks: BackgroundTasks,
    db: AsyncSession = Depends(get_db),
):
    """Self-service RSVP: creates a guest record, generates a QR token, and
    fires invite notifications via the existing email/SMS/WhatsApp pipeline."""
    event = await _get_public_event(event_id, db)

    if event.status != "active":
        raise HTTPException(409, "Registration is not open yet. Please return when the organizer activates this event.")
    if _external_registration_url(event):
        raise HTTPException(409, detail={"message": "Register on the organizer’s website.", "registration_url": _external_registration_url(event)})
    if not event.rsvp_enabled:
        raise HTTPException(400, "RSVP is not open for this event")

    # Closed events are invitation-only — guests must use their personal link.
    if event.invite_mode == "closed":
        raise HTTPException(
            403,
            "This event is by invitation only — please use the personal invite "
            "link sent to you.",
        )

    if _deadline_passed(event):
        raise HTTPException(410, "RSVP has closed for this event")

    if event.rsvp_multi_invitee_enabled:
        return await _submit_multi_invitee_rsvp(event, data, background_tasks, db)

    # Capacity guard (host-set RSVP cap and plan entitlement cap). Once the cap
    # is reached, new RSVPs are queued on the waitlist instead of rejected.
    count = await _rsvp_count(event_id, db)
    is_waitlisted = event.rsvp_capacity is not None and count >= event.rsvp_capacity
    assert_within_guest_cap(event, count)

    await _require_questions_answered(event_id, data.answers, db)

    email = data.email.lower().strip() if data.email else None
    if event.rsvp_collect_email and event.rsvp_email_required and not email:
        raise HTTPException(422, "Email is required.")

    # Validate / normalise phone first, so we can de-dupe on it too.
    phone: str | None = None
    if data.phone and data.phone.strip():
        phone = _normalize_phone(data.phone.strip())
        if phone is None:
            raise HTTPException(
                422,
                "Phone format not recognised. Use E.164 (e.g. +18327941707) or US 10-digit.",
            )
    elif event.rsvp_collect_phone and event.rsvp_phone_required:
        raise HTTPException(422, "Phone is required.")

    # Duplicate guard: block a repeat RSVP from the same email OR phone, so a
    # guest can't keep submitting (and re-triggering their ticket). Uses .first()
    # (not scalar_one_or_none) because a synced sheet can legitimately hold
    # multiple rows for one contact. With neither email nor phone the submission
    # is anonymous — the page-side "already RSVP'd" guard covers the common
    # re-submit there.
    dup_filters = []
    if email and not event.rsvp_allow_duplicate_emails:
        dup_filters.append(Guest.email == email)
    if phone:
        dup_filters.append(Guest.phone == phone)
    if dup_filters:
        existing = (await db.execute(
            select(Guest.id)
            .where(Guest.event_id == event_id, or_(*dup_filters))
            .limit(1)
        )).first()
        if existing:
            raise HTTPException(409, "You've already RSVP'd for this event")

    # When the event requires approval, self-registrations land as "pending":
    # no ticket is issued until a planner approves. Otherwise confirm instantly.
    # Waitlisted takes priority over both — no ticket, no approval queue, just
    # a queued spot promoted later (see _promote_from_waitlist in guests.py).
    needs_approval = event.rsvp_require_approval
    now = datetime.utcnow()

    if is_waitlisted:
        rsvp_status = "waitlisted"
    elif needs_approval:
        rsvp_status = "pending"
    else:
        rsvp_status = "confirmed"

    guest = Guest(
        is_test=data.is_test or event.is_test is True,
        event_id=event_id,
        first_name=data.first_name.strip(),
        last_name=data.last_name.strip(),
        email=email,
        phone=phone,
        sms_consent=bool(data.sms_consent and phone),
        whatsapp_consent=bool(data.whatsapp_consent and phone),
        # Give self-registrations a personal token up front so their Guest Hub
        # link (/r/{invite_token}) works on any device — not just the browser
        # that RSVP'd. Bulk-invited guests already get one when invited.
        invite_token=str(uuid.uuid4()),
        qr_generated_at=now if rsvp_status == "confirmed" else None,
        # invite_sent_at marks that we've delivered their ticket — set it here for
        # instant confirmations so self-registrations count as "invited" in stats.
        invite_sent_at=now if rsvp_status == "confirmed" else None,
        rsvp_status=rsvp_status,
        rsvp_responded_at=now,
        waitlisted_at=now if is_waitlisted else None,
    )
    db.add(guest)
    await db.flush()

    await _save_answers(guest.id, event_id, data.answers, db)
    await _save_shipping(guest, event, data.shipping_address, data.sizes, db)

    queue_guest_sync(db, guest, event=event)
    from ..services.marketing_client import capture_event_outcome
    await capture_event_outcome(db, event, "rsvp_received", guest.id, use_case="rsvp", guest=guest)
    await db.commit()
    await db.refresh(guest)

    if await queue_webhook_event(db, org_id=event.org_id, event_type="guest.created", payload={
        "guest_id": guest.id, "event_id": event.id,
        "first_name": guest.first_name, "last_name": guest.last_name,
        "email": guest.email, "rsvp_status": guest.rsvp_status,
    }):
        await db.commit()

    if is_waitlisted:
        if event.notify_rsvp_responses:
            from .guests import dispatch_simple_notice
            await dispatch_simple_notice(
                background_tasks, event, guest, db,
                "waitlisted", await load_overrides(event.id, db),
            )
            await db.commit()
        return RSVPConfirm(
            id=guest.id,
            qr_token=guest.qr_token,
            invite_token=guest.invite_token,
            first_name=guest.first_name,
            last_name=guest.last_name,
            rsvp_status="waitlisted",
            message="This event is at capacity — you've been added to the waitlist. We'll email you if a spot opens up.",
        )

    if needs_approval:
        if event.notify_rsvp_responses:
            from .guests import dispatch_simple_notice
            await dispatch_simple_notice(
                background_tasks, event, guest, db,
                "approval_pending", await load_overrides(event.id, db),
            )
            await db.commit()
        return RSVPConfirm(
            id=guest.id,
            qr_token=guest.qr_token,
            invite_token=guest.invite_token,
            first_name=guest.first_name,
            last_name=guest.last_name,
            rsvp_status="pending",
            message="RSVP received! The host will confirm your spot and email your ticket.",
        )

    # Approved automatically — fire the ticket in the background.
    if event.notify_rsvp_responses:
        from .guests import dispatch_simple_notice
        await dispatch_simple_notice(
                background_tasks, event, guest, db,
                "rsvp_confirmation", await load_overrides(event.id, db),
        )
    await _send_rsvp_invite(background_tasks, event, guest, db, await load_overrides(event.id, db))
    await queue_webhook_event(db, org_id=event.org_id, event_type="rsvp.confirmed", payload={
        "guest_id": guest.id, "event_id": event.id,
        "first_name": guest.first_name, "last_name": guest.last_name,
    })
    await db.commit()  # persist any message-credit decrements
    return RSVPConfirm(
        id=guest.id,
        qr_token=guest.qr_token,
        invite_token=guest.invite_token,
        first_name=guest.first_name,
        last_name=guest.last_name,
        rsvp_status="confirmed",
        message="RSVP confirmed! Check your email for your ticket.",
    )


@router.post("/link/{rsvp_token}/rsvp", response_model=RSVPConfirm, status_code=201)
async def submit_rsvp_by_link(
    rsvp_token: str,
    data: RSVPSubmit,
    background_tasks: BackgroundTasks,
    db: AsyncSession = Depends(get_db),
):
    """Self-service RSVP through the unguessable public share link."""
    event = await _get_public_event_by_rsvp_token(rsvp_token, db)
    return await submit_rsvp(event.id, data, background_tasks, db)


# ── Personalised (closed-mode) invite links ─────────────────────────────────

async def _get_guest_by_token(invite_token: str, db: AsyncSession) -> tuple[Guest, Event]:
    guest = (await db.execute(
        select(Guest)
        .where((guest_token_matches("invite_token", invite_token)) | (guest_token_matches("qr_token", invite_token)))
        .limit(1)
    )).scalar_one_or_none()
    if not guest:
        raise HTTPException(404, "Invite not found")
    event = await db.get(Event, guest.event_id)
    if not event:
        raise HTTPException(404, "Invite not found")
    await require_public_invitation(event, db)
    return guest, event


async def _pending_guardian_confirmations(guest: Guest, event: Event, db: AsyncSession) -> list[PendingGuardianConfirmation]:
    """Pickup authorizations naming `guest` as guardian that still need their
    own confirmation — never includes admin/legacy or already-confirmed
    entries, and never another guardian's entries."""
    if not event.junior_guardian_handoff_enabled or not event.guardian_authorizations:
        return []
    pending_child_ids = [
        child_id for child_id, entries in event.guardian_authorizations.items()
        for entry in (entries or [])
        if entry.get("guardian_guest_id") == guest.id and not _entry_is_usable(entry)
    ]
    if not pending_child_ids:
        return []
    children = (await db.execute(select(Guest).where(Guest.id.in_(pending_child_ids)))).scalars().all()
    by_id = {c.id: c for c in children}
    out = []
    for child_id in pending_child_ids:
        child = by_id.get(child_id)
        if not child:
            continue
        entry = next(e for e in event.guardian_authorizations[child_id] if e.get("guardian_guest_id") == guest.id)
        out.append(PendingGuardianConfirmation(
            child_guest_id=child_id,
            child_name=f"{child.first_name or ''} {child.last_name or ''}".strip(),
            relationship=entry.get("relationship") or "Authorized guardian",
        ))
    return out


@router.post("/token/{invite_token}/guardian-authorizations/confirm")
async def confirm_guardian_authorizations(
    invite_token: str, body: GuardianConfirmRequest, db: AsyncSession = Depends(get_db),
):
    """A guardian named by someone else (not the submitter) confirms their own
    pending pickup authorizations via their personal invite link — the same
    trust model as submit_invite_token_rsvp (the token itself is the
    credential). Can only ever touch entries where THIS guest is the named
    guardian; never another guardian's entries, never admin/legacy ones."""
    guest, event = await _get_guest_by_token(invite_token, db)
    if not event.junior_guardian_handoff_enabled or not event.guardian_authorizations:
        return {"confirmed": []}
    now_iso = datetime.utcnow().isoformat()
    updates = dict(event.guardian_authorizations)
    confirmed_ids: list[str] = []
    target_children = set(body.child_guest_ids) if body.child_guest_ids else None
    for child_id, entries in updates.items():
        if target_children is not None and child_id not in target_children:
            continue
        changed = False
        new_entries = []
        for entry in entries or []:
            if entry.get("guardian_guest_id") == guest.id and not _entry_is_usable(entry):
                entry = {**entry, "confirmed_at": now_iso}
                changed = True
                confirmed_ids.append(child_id)
            new_entries.append(entry)
        if changed:
            updates[child_id] = new_entries
    event.guardian_authorizations = updates
    await db.commit()
    return {"confirmed": confirmed_ids}


@router.get("/token/{invite_token}/my-juniors", response_model=MyJuniorsOut)
async def list_my_juniors(invite_token: str, db: AsyncSession = Depends(get_db)):
    """A parent's own view of the pickup-authorization state for the children
    THEY registered — a self-service mirror of the admin Junior Operations
    table, scoped to this requester's own party — plus their party's other
    members, always offerable as a pickup guardian regardless of scope."""
    guest, event = await _get_guest_by_token(invite_token, db)
    empty = MyJuniorsOut(
        designation_scope=event.guardian_designation_scope or "party",
        parent_checked_in=bool(guest.admitted),
    )
    if not event.junior_guardian_handoff_enabled:
        return empty

    submitter_id = guest.rsvp_submitter_guest_id or guest.id
    party_rows = (await db.execute(
        select(Guest).where(Guest.event_id == event.id,
                             or_(Guest.id == submitter_id, Guest.rsvp_submitter_guest_id == submitter_id))
    )).scalars().all()
    party = [
        MyPartyMember(guest_id=g.id, name=f"{g.first_name or ''} {g.last_name or ''}".strip())
        for g in party_rows if g.id != guest.id
    ]

    if not event.guardian_authorizations:
        return MyJuniorsOut(
            party=party,
            parent_checked_in=empty.parent_checked_in,
            designation_scope=empty.designation_scope,
        )
    my_child_ids = [
        child_id for child_id, entries in event.guardian_authorizations.items()
        if entries and any(e.get("source") == "rsvp_submitter" and e.get("guardian_guest_id") == guest.id for e in entries)
    ]
    if not my_child_ids:
        return MyJuniorsOut(
            party=party,
            parent_checked_in=empty.parent_checked_in,
            designation_scope=empty.designation_scope,
        )
    all_guest_ids = {guest.id} | {
        entry.get("guardian_guest_id")
        for child_id in my_child_ids
        for entry in event.guardian_authorizations[child_id]
    } | set(my_child_ids)
    guests = (await db.execute(select(Guest).where(Guest.id.in_(all_guest_ids)))).scalars().all()
    by_id = {g.id: g for g in guests}
    juniors = []
    for child_id in my_child_ids:
        child = by_id.get(child_id)
        if not child:
            continue
        guardians = []
        for entry in event.guardian_authorizations[child_id]:
            guardian = by_id.get(entry.get("guardian_guest_id"))
            if not guardian:
                continue
            status = "pending" if not _entry_is_usable(entry) else ("confirmed" if entry.get("source") else "admin")
            guardians.append(MyJuniorGuardian(
                guardian_guest_id=guardian.id,
                name=f"{guardian.first_name or ''} {guardian.last_name or ''}".strip(),
                relationship=entry.get("relationship") or "Authorized guardian",
                status=status,
            ))
        juniors.append(MyJunior(
            child_guest_id=child_id,
            child_name=f"{child.first_name or ''} {child.last_name or ''}".strip(),
            checked_in=bool(child.admitted),
            guardians=guardians,
        ))
    return MyJuniorsOut(
        juniors=juniors,
        party=party,
        parent_checked_in=empty.parent_checked_in,
        designation_scope=empty.designation_scope,
    )


async def _managed_junior_or_403(guest: Guest, event: Event, child_guest_id: str, db: AsyncSession) -> tuple[Guest, list[dict]]:
    """Resolve a junior the requesting parent may manage on event day.

    This is deliberately used by both candidate search and mutation. A valid
    event link by itself must never become a way to search checked-in guests.
    """
    if not event.junior_guardian_handoff_enabled:
        raise HTTPException(400, "This event does not use guardian pickup authorization")
    child = await db.get(Guest, child_guest_id)
    if not child or child.event_id != event.id or child.rsvp_submitter_guest_id != guest.id:
        raise HTTPException(403, "You can only manage pickup authorization for guests you registered")
    entries = (event.guardian_authorizations or {}).get(child.id) or []
    if not entries or not any(entry.get("source") == "rsvp_submitter" and entry.get("guardian_guest_id") == guest.id for entry in entries):
        raise HTTPException(400, "This guest is not marked as a junior needing pickup authorization")
    if not guest.admitted or not child.admitted:
        raise HTTPException(400, "Parent and junior must be checked in before pickup authorization can be changed")
    return child, entries


@router.get("/token/{invite_token}/guardian-search", response_model=list[GuardianSearchResult])
async def search_guardian_candidates(
    invite_token: str, child_guest_id: str, q: str = "", db: AsyncSession = Depends(get_db),
):
    """A parent searches for another checked-in guest to designate as a pickup
    guardian — only when the organizer has opted the event into any_guest
    scope. Deliberately narrow: checked-in guests only, short queries
    rejected, small result cap — never a full guest-list dump."""
    guest, event = await _get_guest_by_token(invite_token, db)
    # Check ownership and event-day state before exposing even capped name
    # matches. An ordinary attendee therefore cannot enumerate other guests.
    await _managed_junior_or_403(guest, event, child_guest_id, db)
    if (event.guardian_designation_scope or "party") != "any_guest":
        raise HTTPException(400, "This event only allows designating guardians from your own party")
    query = q.strip()
    if len(query) < 2:
        return []
    like = f"%{query.lower()}%"
    rows = (await db.execute(
        select(Guest)
        .where(
            Guest.event_id == event.id,
            Guest.admitted.is_(True),
            Guest.id != guest.id,
            or_(func.lower(Guest.first_name).like(like), func.lower(Guest.last_name).like(like)),
        )
        .limit(10)
    )).scalars().all()
    return [
        GuardianSearchResult(guest_id=g.id, name=f"{g.first_name or ''} {g.last_name or ''}".strip())
        for g in rows
    ]


@router.post("/token/{invite_token}/guardian-authorizations")
async def add_guardian_authorization(
    invite_token: str, body: GuardianAddRequest, db: AsyncSession = Depends(get_db),
):
    """A parent (resolved by their own token) adds a pickup-authorized
    guardian for one of THEIR OWN junior invitees — never someone else's
    child, never an admin-only designation. The new guardian still needs to
    confirm via their own link before it's usable (see
    guardian-authorizations/confirm)."""
    guest, event = await _get_guest_by_token(invite_token, db)
    child, existing_entries = await _managed_junior_or_403(guest, event, body.child_guest_id, db)
    guardian = await db.get(Guest, body.guardian_guest_id)
    if not guardian or guardian.event_id != event.id:
        raise HTTPException(404, "Guardian not found for this event")
    if guardian.id == child.id:
        raise HTTPException(400, "A junior cannot be their own guardian")
    in_party = guardian.id == guest.id or guardian.rsvp_submitter_guest_id == guest.id
    if not in_party and (event.guardian_designation_scope or "party") != "any_guest":
        raise HTTPException(400, "This event only allows designating guardians from your own party")
    if not in_party and not guardian.admitted:
        raise HTTPException(400, "Guardian must be checked in before they can be designated")
    if any(e.get("guardian_guest_id") == guardian.id for e in existing_entries):
        raise HTTPException(409, "That guardian is already authorized for this guest")
    updates = dict(event.guardian_authorizations or {})
    updates[child.id] = existing_entries + [{
        "guardian_guest_id": guardian.id,
        "relationship": body.relationship.strip() or "Authorized guardian",
        "source": "guardian_hub_other",
        "confirmed_at": None,
    }]
    event.guardian_authorizations = updates
    await db.commit()
    return {"ok": True}


@router.get("/token/{invite_token}", response_model=InviteTokenPageOut)
async def get_invite_token_page(invite_token: str, db: AsyncSession = Depends(get_db)):
    """Personalised invite page for a single guest (closed mode)."""
    guest, event = await _get_guest_by_token(invite_token, db)
    return InviteTokenPageOut(
        event=await _invite_page_out(event, db),
        guest=InviteGuestPrefill(
            first_name=guest.first_name,
            last_name=guest.last_name,
            email=guest.email,
            phone=guest.phone,
            sms_consent=bool(guest.sms_consent),
            whatsapp_consent=bool(guest.whatsapp_consent),
            rsvp_status=guest.rsvp_status,
            email_locked=bool(guest.email),
            phone_locked=bool((event.setup_preferences or {}).get("personal_invitation_single_use")),
            identity_locked=bool((event.setup_preferences or {}).get("personal_invitation_single_use")),
        ),
        deadline_passed=_deadline_passed(event),
        already_responded=guest.rsvp_status in ("confirmed", "declined") or (bool((event.setup_preferences or {}).get("personal_invitation_single_use")) and (guest.rsvp_responded_at is not None or guest.rsvp_status != "invited")),
        pending_guardian_confirmations=await _pending_guardian_confirmations(guest, event, db),
    )


@router.post("/token/{invite_token}/rsvp", response_model=RSVPConfirm)
async def submit_invite_token_rsvp(
    invite_token: str,
    data: RSVPTokenSubmit,
    background_tasks: BackgroundTasks,
    db: AsyncSession = Depends(get_db),
):
    """An invited guest confirms or declines via their personal link. The token
    binds to exactly one guest row, so it can only ever update that guest —
    a forwarded link can't register anyone new. Editable until the deadline."""
    guest, event = await _get_guest_by_token(invite_token, db)
    if guest.paid_ticket_order_id or (guest.rsvp_notes or "").startswith("Paid ticket order: "):
        raise HTTPException(409, "This ticket is managed through its purchase. Use your order link for ticket changes.")

    if _deadline_passed(event):
        raise HTTPException(410, "RSVP has closed for this event")

    # Serialize personal-link confirmations; invited people do not reserve seats.
    event = (await db.execute(
        select(Event).where(Event.id == event.id).with_for_update()
        .execution_options(populate_existing=True)
    )).scalar_one()
    await db.refresh(guest)
    if _deadline_passed(event):
        raise HTTPException(410, "Registration closed for this event")
    identity_locked = bool((event.setup_preferences or {}).get("personal_invitation_single_use"))
    if identity_locked:
        # The event lock serializes competing submissions before checking use.
        if guest.rsvp_responded_at is not None or guest.rsvp_status != "invited":
            raise HTTPException(409, "This invitation has already been used. Contact the organizer to change your response.")
        for field in ("first_name", "last_name"):
            supplied = getattr(data, field)
            if supplied is not None and supplied != getattr(guest, field):
                raise HTTPException(409, "This invitation is tied to the invited name and phone. Contact the organizer for corrections.")
        if data.phone is not None:
            from ..services.source_invitations import phone_key
            if phone_key(data.phone) != phone_key(guest.phone):
                raise HTTPException(409, "This invitation is tied to the invited name and phone. Contact the organizer for corrections.")
    waitlisting = False
    previous_status = guest.rsvp_status
    if data.status == "confirmed":
        if guest.rsvp_status != "confirmed" and event.rsvp_capacity is not None:
            confirmed = await db.scalar(select(func.count()).where(
                Guest.event_id == event.id, Guest.rsvp_status == "confirmed",
            )) or 0
            if confirmed >= event.rsvp_capacity:
                from ..services.capacity_waitlist import enabled
                if enabled(event):waitlisting = True
                else:raise HTTPException(409, "Registration is full. Please contact the organizer.")
        await _require_questions_answered(event.id, data.answers, db)

    # Locked invitations retain organizer-owned identity; other events allow corrections.
    if event.source_url and not identity_locked:
        from ..services.guest_identity import remember_source_identity
        await remember_source_identity(db, guest)
    if not identity_locked and data.first_name and data.first_name.strip():
        guest.first_name = data.first_name.strip()
    if not identity_locked and data.last_name and data.last_name.strip():
        guest.last_name = data.last_name.strip()
    if not identity_locked and data.phone and data.phone.strip():
        phone = _normalize_phone(data.phone.strip())
        if phone is None:
            raise HTTPException(
                422,
                "Phone format not recognised. Use E.164 (e.g. +18327941707) or US 10-digit.",
            )
        guest.phone = phone
    guest.sms_consent = bool(data.sms_consent and guest.phone)
    guest.whatsapp_consent = bool(data.whatsapp_consent and guest.phone)

    guest.rsvp_status = "waitlisted" if waitlisting else data.status
    guest.waitlisted_at = (guest.waitlisted_at or datetime.utcnow()) if waitlisting else None
    guest.rsvp_responded_at = datetime.utcnow()
    from ..services.marketing_client import capture_event_outcome
    await capture_event_outcome(db, event, "rsvp_received", guest.id, use_case="rsvp", guest=guest)
    queue_guest_sync(db, guest, event=event)
    await _save_answers(guest.id, event.id, data.answers, db, replace=True)
    if data.status == "confirmed" and not waitlisting:
        await _save_shipping(guest, event, data.shipping_address, data.sizes, db)

    if waitlisting:
        await db.commit()
        await db.refresh(guest)
        if event.notify_rsvp_responses and previous_status != 'waitlisted':
            from .guests import dispatch_simple_notice
            await dispatch_simple_notice(background_tasks,event,guest,db,'waitlisted',await load_overrides(event.id,db))
        await db.commit()
        return RSVPConfirm(id=guest.id,qr_token='',first_name=guest.first_name,last_name=guest.last_name,rsvp_status='waitlisted',message="All confirmed places are taken. You're on the waiting list. A place is not guaranteed; we'll notify you if one becomes available.")

    if data.status == "confirmed":
        if not guest.qr_generated_at:
            guest.qr_generated_at = datetime.utcnow()
        await db.commit()
        await db.refresh(guest)
        if event.notify_rsvp_responses:
            from .guests import dispatch_simple_notice
            await dispatch_simple_notice(
                background_tasks, event, guest, db,
                "rsvp_confirmation", await load_overrides(event.id, db),
            )
        # Issue the ticket now that they've confirmed.
        await _send_rsvp_invite(background_tasks, event, guest, db, await load_overrides(event.id, db))
        await queue_webhook_event(db, org_id=event.org_id, event_type="rsvp.confirmed", payload={
            "guest_id": guest.id, "event_id": event.id,
            "first_name": guest.first_name, "last_name": guest.last_name,
        })
        await db.commit()  # persist any message-credit decrements
        message = "You're confirmed! Check your email for your ticket."
    else:
        # Guest declined — send the decline-confirmation template (email + SMS),
        # but only if the organizer opted in (off by default → stays silent).
        if event.notify_rsvp_responses:
            from .guests import dispatch_simple_notice
            await dispatch_simple_notice(background_tasks, event, guest, db, "rsvp_decline", await load_overrides(event.id, db))
        from .guests import _promote_from_waitlist
        await _promote_from_waitlist(background_tasks, event, db)
        await db.commit()
        await db.refresh(guest)
        message = "Thanks for letting us know — we'll miss you!"

    return RSVPConfirm(
        id=guest.id,
        qr_token=guest.qr_token,
        first_name=guest.first_name,
        last_name=guest.last_name,
        rsvp_status=guest.rsvp_status,
        message=message,
    )


@router.get("/token/{invite_token}/app-party", response_model=GuestAppPartyOut)
async def app_party(invite_token: str, response: Response, db: AsyncSession = Depends(get_db)):
    """Read-only credentials/status for self, registered dependants and trusted juniors.

    Being in the same party alone does NOT expose another attendee's credential.
    Existing scanner authorization still controls every admission and handoff.
    """
    guest, event = await _get_guest_by_token(invite_token, db)
    if event.guest_hub_layout != "app":
        raise HTTPException(404, "Event App is not enabled")
    response.headers["Cache-Control"] = "no-store, private"
    authorizations = event.guardian_authorizations or {}
    trusted_children = [child for child, entries in authorizations.items()
                        if any(entry.get("guardian_guest_id") == guest.id and _entry_is_usable(entry)
                               for entry in (entries or []))]
    # A junior's credential must never expose adult or sibling credentials.
    is_junior = guest.id in authorizations
    scopes = [Guest.id == guest.id]
    if not is_junior:
        scopes.append(Guest.rsvp_submitter_guest_id == guest.id)
        if event.junior_guardian_handoff_enabled and trusted_children:
            scopes.append(Guest.id.in_(trusted_children))
    members = (await db.execute(select(Guest).where(Guest.event_id == event.id, or_(*scopes)))).scalars().all()
    ids = [member.id for member in members]
    ranked = select(ScanEvent.id, func.row_number().over(
        partition_by=ScanEvent.guest_id,
        order_by=(ScanEvent.scanned_at.desc(), ScanEvent.id.desc()),
    ).label("rank")).where(ScanEvent.event_id == event.id,
                           ScanEvent.guest_id.in_(ids), ScanEvent.denied.is_(False)).subquery()
    scans = (await db.execute(select(ScanEvent).join(ranked, ScanEvent.id == ranked.c.id)
                             .where(ranked.c.rank == 1))).scalars().all()
    by_guest = {scan.guest_id: scan for scan in scans}
    zone_ids = {scan.zone_id for scan in scans if scan.zone_id}
    zones = (await db.execute(select(Zone).where(Zone.event_id == event.id, Zone.id.in_(zone_ids)))).scalars().all() if zone_ids else []
    zone_names = {zone.id: zone.name for zone in zones}
    rows = []
    for member in members:
        scan = by_guest.get(member.id)
        junior = member.id in authorizations
        status = "Checked in" if member.admitted else "Not checked in"
        if scan:
            if scan.zone_id and scan.direction == "in":
                status = f"In {zone_names.get(scan.zone_id, 'event zone')}"
            elif scan.direction == "out":
                status = "Collected" if junior and scan.guardian_guest_id else ("Left zone" if scan.zone_id else "Checked out")
        confirmed = member.admitted or member.rsvp_status == "confirmed" or not event.rsvp_enabled
        rows.append({"id": member.id, "name": f"{member.first_name} {member.last_name}".strip(),
                     "qr_token": member.qr_token if confirmed else None,
                     "relationship": member.rsvp_relationship, "rsvp_status": member.rsvp_status,
                     "admitted": member.admitted, "is_junior": junior,
                     "checked_out": bool(scan and not scan.zone_id and scan.direction == "out"),
                     "status": status, "status_at": scan.scanned_at.isoformat() + "Z" if scan else None})
    return {"viewer_id": guest.id, "members": rows, "as_of": datetime.utcnow().isoformat() + "Z"}
