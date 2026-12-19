"""Explicit recorded gender only: never infer it from a name or contact."""
from sqlalchemy import select
from ..models import Guest, RSVPAnswer, RSVPQuestion, GuestProfileAudit


def normalize_gender(value):
    return {'male':'Male','m':'Male','female':'Female','f':'Female',
            'other':'Other','non-binary':'Other','nonbinary':'Other',
            'prefer not to say':'Prefer not to say'}.get(str(value or '').strip().casefold())


async def gender_answers(db, event_id):
    rows = await db.execute(select(RSVPAnswer.guest_id, RSVPAnswer.answer, RSVPQuestion.question)
        .join(RSVPQuestion, RSVPQuestion.id == RSVPAnswer.question_id)
        .join(Guest, Guest.id == RSVPAnswer.guest_id)
        .where(Guest.event_id == event_id, RSVPQuestion.event_id == event_id)
        .order_by(RSVPAnswer.answered_at, RSVPAnswer.id))
    answers = {}
    for gid, value, question in rows:
        label = question.strip().casefold()
        if label in ('gender', 'sex', 'male or female') or 'gender' in label:
            normalized = normalize_gender(value)
            if normalized:
                answers[gid] = normalized
    # Organizer corrections override imported values and original RSVP answers.
    audits = await db.scalars(select(GuestProfileAudit).where(
        GuestProfileAudit.event_id == event_id).order_by(GuestProfileAudit.created_at, GuestProfileAudit.id))
    for audit in audits:
        if "gender" in (audit.after or {}):
            answers[audit.guest_id] = normalize_gender(audit.after["gender"])
    return answers


async def demographics(db, event_id):
    overrides = await gender_answers(db, event_id)
    result = {key: dict(male=0, female=0, other=0, not_provided=0, total=0) for key in ('all', 'confirmed')}
    for gid, gender, status in (await db.execute(select(Guest.id, Guest.gender, Guest.rsvp_status).where(Guest.event_id == event_id))):
        recorded = overrides.get(gid, normalize_gender(gender))
        key = {'Male':'male','Female':'female','Other':'other'}.get(recorded, 'not_provided')
        for scope in ('all', 'confirmed') if status == 'confirmed' else ('all',):
            result[scope][key] += 1
            result[scope]['total'] += 1
    return result
