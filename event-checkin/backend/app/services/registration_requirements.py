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
