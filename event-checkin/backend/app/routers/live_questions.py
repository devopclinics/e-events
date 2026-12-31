"""Parent question link and scoped team access to the existing speaker inbox.

Parent submissions default to anonymous; an optional name never creates a guest.
"""
import hashlib
import secrets
import re
import time
import uuid
from datetime import datetime, timedelta, timezone
from typing import Literal

import jwt
from fastapi import APIRouter, Depends, HTTPException, Request, Query
from pydantic import BaseModel, Field, field_validator
from sqlalchemy import select, func
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from ..auth import get_current_user
from ..config import settings
from ..database import get_db
from ..models import Event, GuestSpeaker, LiveAccessLink, SpeakerQuestion, User
from .. import ratelimit
from .engagement import _require_live_admin
from .speakers import _question_out

router = APIRouter()


async def question_event(event_id, db):
    event = await db.get(Event, event_id)
    if not event or not event.engagement_enabled or not event.speaker_enabled or event.cancelled or event.status not in ('active', 'ended'):
        raise HTTPException(404, 'Questions are unavailable for this event')
    from ..services.public_event_policy import require_safe_event_communications
    await require_safe_event_communications(event, db)
    return event


async def question_speakers(event, db):
    rows = list((await db.scalars(select(GuestSpeaker).where(GuestSpeaker.event_id == event.id,
        GuestSpeaker.is_active.is_(True)).order_by(GuestSpeaker.sort_order, GuestSpeaker.name))).all())
    allowed = (event.setup_preferences or {}).get('live_question_speaker_ids')
    if isinstance(allowed, list):
        rows = [row for row in rows if row.id in allowed]
    return [row for row in rows if not any(role in (row.title or '').casefold()
        for role in ('moderator', 'facilitator'))]


async def parent_link(code, db):
    link = await db.get(LiveAccessLink, code)
    now = datetime.now(timezone.utc)
    if not link or link.role != 'parent_questions':
        raise HTTPException(404, 'Question link not found')
    expiry = link.expires_at if link.expires_at.tzinfo else link.expires_at.replace(tzinfo=timezone.utc)
    if expiry <= now:
        raise HTTPException(410, 'This question link has expired')
    return link, await question_event(link.event_id, db)


async def team_link(code, db):
    link = await db.get(LiveAccessLink, code)
    if not link or link.role not in ('presenter', 'moderator', 'speaker'):
        raise HTTPException(404, 'Team link not found')
    try:
        claims = jwt.decode(link.access_token, settings.engagement_internal_token, algorithms=['HS256'],
            issuer='guesthub', audience='engagement')
    except jwt.PyJWTError:
        raise HTTPException(410, 'Your team link has expired')
    expiry = link.expires_at if link.expires_at.tzinfo else link.expires_at.replace(tzinfo=timezone.utc)
    if expiry <= datetime.now(timezone.utc) or claims.get('event_id') != link.event_id:
        raise HTTPException(410, 'Your team link has expired')
    return link, claims, await question_event(link.event_id, db)


class ParentLinkIn(BaseModel):
    hours: int = Field(default=168, ge=1, le=720)


@router.post('/events/{event_id}/live/parent-question-link')
async def create_parent_link(event_id: str, body: ParentLinkIn, user: User = Depends(get_current_user), db: AsyncSession = Depends(get_db)):
    event = await question_event(event_id, db)
    await _require_live_admin(event, user, db)
    code = secrets.token_urlsafe(12)
    expiry = datetime.now(timezone.utc) + timedelta(hours=body.hours)
    db.add(LiveAccessLink(code=code, event_id=event.id, role='parent_questions', access_token='',
        expires_at=expiry, created_by=user.id))
    await db.commit()
    return {'url': f"{(settings.public_base_url or 'https://festio.events').rstrip('/')}/questions/{code}",
            'expires_at': expiry, 'anonymous_default': True, 'optional_name': True}


@router.get('/live/questions/{code}')
async def parent_question_info(code: str, db: AsyncSession = Depends(get_db)):
    _, event = await parent_link(code, db)
    return await audience_question_info(event, db)


async def audience_question_info(event, db):
    speakers = await question_speakers(event, db)
    return {'event_name': event.name, 'speakers': [{'id': s.id, 'name': s.name, 'title': s.title} for s in speakers],
            'anonymous_default': True, 'optional_name': True}


class ParentQuestionIn(BaseModel):
    request_id: uuid.UUID
    recipient_type: Literal['speakers', 'participants', 'event_team'] = 'speakers'
    anonymous: bool = True
    submitted_name: str | None = Field(default=None, max_length=100)
    speaker_id: str | None = Field(default=None, max_length=36)
    body: str = Field(min_length=1, max_length=3000)

    @field_validator('body')
    @classmethod
    def clean(cls, value):
        if not value.strip():
            raise ValueError('Enter your question')
        return value.strip()


@router.post('/live/questions/{code}', status_code=201)
async def submit_parent_question(code: str, body: ParentQuestionIn, request: Request, db: AsyncSession = Depends(get_db)):
    _, event = await parent_link(code, db)
    return await submit_audience_question(f'parent-question:{code}', event, body, request, db)


async def submit_audience_question(namespace, event, body, request, db, *, rate_scope="parent-question", rate_max=20):
    if body.recipient_type != 'speakers' and body.speaker_id:
        raise HTTPException(422, 'Choose a speaker only for questions addressed to speakers')
    name = None if body.anonymous else (body.submitted_name or '').strip()
    if not body.anonymous and not name:
        raise HTTPException(422, 'Enter your name, or choose to send anonymously')
    question_id = str(uuid.uuid5(uuid.NAMESPACE_URL, f'{namespace}:{body.request_id}'))
    existing = await db.get(SpeakerQuestion, question_id)
    if existing:
        if (existing.body, existing.speaker_id, existing.anonymous, existing.submitted_name, existing.recipient_type) != (body.body, body.speaker_id, body.anonymous, name, body.recipient_type):
            raise HTTPException(409, 'This request was already used. Start a new question.')
        return {'id': existing.id, 'status': 'received'}
    speaker = None
    if body.speaker_id:
        speaker = next((s for s in await question_speakers(event, db) if s.id == body.speaker_id), None)
        if not speaker:
            raise HTTPException(422, 'Choose an active speaker for this event')
    # Match the platform public limiter: use the edge client address, not the
    # internal reverse proxy shared by unrelated participants.
    client_ip = request.headers.get("cf-connecting-ip") or (request.client.host if request.client else "unknown")
    key = hashlib.sha256(f"{event.id}:{client_ip}".encode()).hexdigest()
    if not await ratelimit._hit(f'rl:{rate_scope}:{key}:{int(time.time())//3600}', rate_max, 3600, fail_closed=True):
        raise HTTPException(429, 'You have sent several questions. Please try again later.')
    row = SpeakerQuestion(id=question_id, event_id=event.id, speaker_id=speaker.id if speaker else None,
        speaker_name=speaker.name if speaker else None, recipient_type=body.recipient_type, body=body.body, anonymous=body.anonymous, guest_id=None, submitted_name=name)
    db.add(row)
    try:
        await db.commit()
    except IntegrityError:
        await db.rollback()
        existing = await db.get(SpeakerQuestion, question_id)
        if not existing or (existing.body, existing.speaker_id, existing.anonymous, existing.submitted_name, existing.recipient_type) != (body.body, body.speaker_id, body.anonymous, name, body.recipient_type):
            raise HTTPException(409, 'This request was already used. Start a new question.')
    return {'id': question_id, 'status': 'received'}


async def join_question_event(join_code, db):
    code = join_code.strip().upper()
    if not re.fullmatch(r'[A-Z0-9]{6}', code):
        raise HTTPException(404, 'Question link not found')
    event_id = await db.scalar(select(Event.id).where(Event.engagement_join_code == code))
    return await question_event(event_id, db)


@router.get('/live/join/{join_code}/questions')
async def join_question_info(join_code: str, db: AsyncSession = Depends(get_db)):
    return await audience_question_info(await join_question_event(join_code, db), db)


@router.post('/live/join/{join_code}/questions', status_code=201)
async def submit_join_question(join_code: str, body: ParentQuestionIn, request: Request, db: AsyncSession = Depends(get_db)):
    event = await join_question_event(join_code, db)
    # The public QR is used by a room sharing one Wi-Fi address. Keep a bounded
    # venue limit separate from the legacy household question-link limit.
    return await submit_audience_question(f'live-join-question:{event.id}', event, body, request, db,
        rate_scope='live-join-question', rate_max=600)


@router.get('/events/live/share/{code}/speaker-questions')
async def scoped_questions(code: str, speaker_id: str | None = None, offset: int = Query(default=0, ge=0), limit: int = Query(default=200, ge=1, le=200), db: AsyncSession = Depends(get_db)):
    link, claims, event = await team_link(code, db)
    criteria = [SpeakerQuestion.event_id == event.id]
    if link.role == 'speaker':
        criteria.append(SpeakerQuestion.speaker_id.in_(claims.get('allowed_speaker_ids') or []))
    if speaker_id in ('participants', 'event_team'):
        criteria.append(SpeakerQuestion.recipient_type == speaker_id)
    elif speaker_id == 'general':
        criteria.extend([SpeakerQuestion.speaker_id.is_(None), SpeakerQuestion.recipient_type == 'speakers'])
    elif speaker_id:
        criteria.append(SpeakerQuestion.speaker_id == speaker_id)
    total = await db.scalar(select(func.count()).select_from(SpeakerQuestion).where(*criteria))
    rows = list((await db.scalars(select(SpeakerQuestion).where(*criteria).order_by(SpeakerQuestion.created_at.asc(), SpeakerQuestion.id).offset(offset).limit(limit))).all())
    return {'items': [_question_out(row) for row in rows], 'total': total}


class ReviewQuestionIn(BaseModel):
    status: Literal['new', 'reviewed', 'answered']


@router.patch('/events/live/share/{code}/speaker-questions/{question_id}')
async def scoped_review(code: str, question_id: str, body: ReviewQuestionIn, db: AsyncSession = Depends(get_db)):
    link, claims, event = await team_link(code, db)
    row = await db.get(SpeakerQuestion, question_id)
    if not row or row.event_id != event.id:
        raise HTTPException(404, 'Question not found')
    if link.role == 'speaker' and (row.speaker_id not in (claims.get('allowed_speaker_ids') or []) or body.status not in ('new', 'answered')):
        raise HTTPException(403, 'You can only mark your assigned speaker questions answered or unanswered')
    row.status = body.status
    await db.commit()
    return _question_out(row)


async def feature_token(event, row, action, operator_subject=None):
    now = datetime.now(timezone.utc)
    token = jwt.encode({'iss': 'guesthub', 'aud': 'engagement-question', 'iat': now,
        'exp': now + timedelta(seconds=60), 'event_id': event.id, 'org_id': event.org_id,
        'question_id': row.id, 'text': row.body, 'speaker': row.speaker_name, 'operator_subject': operator_subject,
        'recipient_label': row.speaker_name or {'speakers': 'All speakers', 'participants': 'Participants', 'event_team': 'Event team'}.get(row.recipient_type, 'All speakers'),
        'submitted_name': None if row.anonymous else row.submitted_name, 'action': action},
        settings.engagement_internal_token, algorithm='HS256')
    return {'token': token}


class FeatureQuestionIn(BaseModel):
    action: Literal['show', 'hide'] = 'show'


@router.post('/events/{event_id}/live/speaker-questions/{question_id}/display-token')
async def organizer_feature_token(event_id: str, question_id: str, body: FeatureQuestionIn, user: User = Depends(get_current_user), db: AsyncSession = Depends(get_db)):
    event = await question_event(event_id, db)
    await _require_live_admin(event, user, db)
    row = await db.get(SpeakerQuestion, question_id)
    if not row or row.event_id != event.id:
        raise HTTPException(404, 'Question not found')
    return await feature_token(event, row, body.action)


@router.post('/events/live/share/{code}/speaker-questions/{question_id}/display-token')
async def scoped_feature_token(code: str, question_id: str, body: FeatureQuestionIn, db: AsyncSession = Depends(get_db)):
    link, claims, event = await team_link(code, db)
    if link.role not in ('presenter', 'moderator', 'speaker'):
        raise HTTPException(403, 'Your team link cannot operate this display')
    row = await db.get(SpeakerQuestion, question_id)
    if not row or row.event_id != event.id:
        raise HTTPException(404, 'Question not found')
    if link.role == 'speaker' and row.speaker_id not in (claims.get('allowed_speaker_ids') or []):
        raise HTTPException(404, 'Question not assigned to this speaker')
    return await feature_token(event, row, body.action, claims['sub'] if link.role == 'speaker' else None)
