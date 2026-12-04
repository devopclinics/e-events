"""Event-owned explicit acknowledgements; no policy is inferred from event names."""
from fastapi import HTTPException
from sqlalchemy import select
from ..models import Event, RSVPQuestion

async def require_acknowledgements(event_id, answers, db):
    event = await db.get(Event, event_id)
    rules = (event.setup_preferences or {}).get('registration_acknowledgements', []) if event else []
    for rule in rules:
        question = await db.scalar(select(RSVPQuestion).where(RSVPQuestion.id == rule['question_id'], RSVPQuestion.event_id == event_id))
        if not question:
            raise HTTPException(409, 'Registration requirements need organizer attention. Please try again later.')
        if answers.get(question.id) != rule['accepted_answer']:
            raise HTTPException(422, 'Please confirm: ' + question.question)


def public_acknowledgements(event):
    preferences = event.setup_preferences or {}
    ids = (preferences.get('learning_series') or {}).get('registration_question_ids') or {}
    result = []
    for rule in preferences.get('registration_acknowledgements') or []:
        qid = rule.get('question_id')
        if not qid or not isinstance(rule.get('accepted_answer'), str):
            continue
        message = 'To register, please accept this participation requirement.'
        if qid == ids.get('age'):
            message = 'This event is for adults 18 and older. You must be at least 18 on the event date to register.'
        elif qid == ids.get('conduct'):
            message = 'To register, you must agree to respectful participation and understand that this is an educational event, not a matchmaking service.'
        result.append({'question_id': qid, 'accepted_answer': rule['accepted_answer'], 'message': message})
    return result
