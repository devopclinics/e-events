"""Speaker Showcase add-on — a public page listing an event's guest speakers.

Two routers:
  * `router`         — admin endpoints at /api/events, paid-gated + speaker_enabled.
  * `speaker_router`  — public, no-auth, at /api/speakers.
"""
import uuid
import hashlib
import time
from typing import Literal
from pydantic import BaseModel, Field, field_validator

from fastapi import APIRouter, Depends, File, HTTPException, UploadFile, Query
from sqlalchemy import select, func
from sqlalchemy.ext.asyncio import AsyncSession

from .. import storage, ratelimit
from sqlalchemy.exc import IntegrityError
from ..database import get_db
from ..models import Event, GuestSpeaker, User, SpeakerQuestion
from ..schemas import GuestSpeakerCreate, GuestSpeakerUpdate, GuestSpeakerOut, SpeakerSettingsOut, SpeakerPageOut
from ..auth import require_paid_event_admin, require_paid_event_member
# Same image-upload validation used for event cover images — no separate
# copy of the magic-byte signature checks to drift out of sync.
from .events import ALLOWED_IMAGE_TYPES, MAX_IMAGE_SIZE, _detected_image_type

router = APIRouter()
speaker_router = APIRouter()


# ── helpers ───────────────────────────────────────────────────────────────────

async def _speaker_event(event_id: str, db: AsyncSession) -> Event:
    ev = await db.get(Event, event_id)
    if not ev:
        raise HTTPException(404, "Event not found")
    if not ev.speaker_enabled:
        raise HTTPException(400, "Speaker Showcase is not enabled for this event")
    return ev


async def ensure_speaker_token(event: Event, db: AsyncSession) -> str:
    """Lazily mint the event's unguessable speaker token (cf. registry_token)."""
    if not event.speaker_token:
        event.speaker_token = str(uuid.uuid4())
        await db.commit()
        await db.refresh(event)
    return event.speaker_token


def _speaker_out(speaker: GuestSpeaker) -> GuestSpeakerOut:
    return GuestSpeakerOut(
        id=speaker.id, event_id=speaker.event_id, name=speaker.name, title=speaker.title,
        bio=speaker.bio, photo_url=speaker.photo_url, social_links=speaker.social_links or [],
        sort_order=speaker.sort_order, is_active=speaker.is_active,
    )


async def _get_speaker(event_id: str, speaker_id: str, db: AsyncSession) -> GuestSpeaker:
    speaker = await db.get(GuestSpeaker, speaker_id)
    if not speaker or speaker.event_id != event_id:
        raise HTTPException(404, "Speaker not found")
    return speaker


# ── Admin: speakers CRUD ────────────────────────────────────────────────────────

@router.get("/{event_id}/speakers", response_model=list[GuestSpeakerOut])
async def list_speakers(event_id: str, db: AsyncSession = Depends(get_db),
                        _: User = Depends(require_paid_event_member)):
    await _speaker_event(event_id, db)
    rows = (await db.execute(
        select(GuestSpeaker).where(GuestSpeaker.event_id == event_id)
        .order_by(GuestSpeaker.sort_order, GuestSpeaker.created_at)
    )).scalars().all()
    return [_speaker_out(s) for s in rows]


@router.post("/{event_id}/speakers", response_model=GuestSpeakerOut, status_code=201)
async def create_speaker(event_id: str, data: GuestSpeakerCreate, db: AsyncSession = Depends(get_db),
                         _: User = Depends(require_paid_event_admin)):
    await _speaker_event(event_id, db)
    speaker = GuestSpeaker(
        event_id=event_id, name=data.name, title=data.title, bio=data.bio,
        photo_url=data.photo_url, social_links=[l.model_dump() for l in data.social_links],
        sort_order=data.sort_order,
    )
    db.add(speaker)
    await db.commit()
    await db.refresh(speaker)
    return _speaker_out(speaker)


@router.post("/{event_id}/speakers/upload-photo")
async def upload_speaker_photo(
    event_id: str,
    file: UploadFile = File(...),
    db: AsyncSession = Depends(get_db),
    _: User = Depends(require_paid_event_admin),
):
    await _speaker_event(event_id, db)
    if file.content_type not in ALLOWED_IMAGE_TYPES:
        raise HTTPException(400, f"Unsupported file type '{file.content_type}'. Use JPEG, PNG, WebP or GIF.")
    data = await file.read()
    if len(data) > MAX_IMAGE_SIZE:
        raise HTTPException(413, "Image too large — maximum 10 MB.")
    detected_type = _detected_image_type(data)
    if detected_type != file.content_type:
        raise HTTPException(400, "This is not a valid JPEG, PNG, WebP, or GIF image. Export it again and retry.")
    ext = {"image/jpeg": "jpg", "image/png": "png", "image/webp": "webp", "image/gif": "gif"}.get(file.content_type, "jpg")
    filename = f"{event_id}-speaker-{uuid.uuid4().hex[:8]}.{ext}"
    url = storage.save(f"speakers/{filename}", data, file.content_type)
    return {"url": url}


@router.put("/{event_id}/speakers/{speaker_id}", response_model=GuestSpeakerOut)
async def update_speaker(event_id: str, speaker_id: str, data: GuestSpeakerUpdate,
                         db: AsyncSession = Depends(get_db),
                         _: User = Depends(require_paid_event_admin)):
    await _speaker_event(event_id, db)
    speaker = await _get_speaker(event_id, speaker_id, db)
    for k, v in data.model_dump(exclude_unset=True).items():
        setattr(speaker, k, v)
    await db.commit()
    await db.refresh(speaker)
    return _speaker_out(speaker)


@router.delete("/{event_id}/speakers/{speaker_id}", status_code=204)
async def delete_speaker(event_id: str, speaker_id: str, db: AsyncSession = Depends(get_db),
                         _: User = Depends(require_paid_event_admin)):
    await _speaker_event(event_id, db)
    speaker = await _get_speaker(event_id, speaker_id, db)
    await db.delete(speaker)
    await db.commit()


@router.get("/{event_id}/speakers/settings", response_model=SpeakerSettingsOut)
async def get_speaker_settings(event_id: str, db: AsyncSession = Depends(get_db),
                               _: User = Depends(require_paid_event_member)):
    ev = await _speaker_event(event_id, db)
    token = await ensure_speaker_token(ev, db)
    return SpeakerSettingsOut(speaker_token=token, speaker_show_before_rsvp=ev.speaker_show_before_rsvp)


# ── Public speaker page (no auth, by unguessable token) ────────────────────────

async def _event_by_speaker_token(token: str, db: AsyncSession) -> Event:
    ev = await db.scalar(select(Event).where(Event.speaker_token == token))
    if not ev or not ev.speaker_enabled:
        raise HTTPException(404, "Speaker page not found")
    return ev


@speaker_router.get("/{token}", response_model=SpeakerPageOut)
async def public_speakers(token: str, db: AsyncSession = Depends(get_db)):
    ev = await _event_by_speaker_token(token, db)
    rows = (await db.execute(
        select(GuestSpeaker)
        .where(GuestSpeaker.event_id == ev.id, GuestSpeaker.is_active.is_(True))
        .order_by(GuestSpeaker.sort_order, GuestSpeaker.created_at)
    )).scalars().all()
    return SpeakerPageOut(event_name=ev.name, speakers=[_speaker_out(s) for s in rows])


class SpeakerQuestionCreate(BaseModel):
    token: str = Field(min_length=1, max_length=255)
    request_id: uuid.UUID
    speaker_id: str | None = Field(default=None, max_length=36)
    anonymous: bool = True
    body: str = Field(min_length=1, max_length=3000)

    @field_validator("body")
    @classmethod
    def clean_body(cls, value):
        value = value.strip()
        if not value:
            raise ValueError("Please enter your question")
        return value


class SpeakerQuestionStatus(BaseModel):
    status: Literal["new", "reviewed", "answered"]


def _question_out(row):
    return {"id": row.id, "speaker_id": row.speaker_id, "speaker_name": row.speaker_name, "recipient_type": row.recipient_type,
            "anonymous": row.anonymous, "submitted_name": None if row.anonymous else row.submitted_name,
            "body": row.body, "status": row.status, "created_at": row.created_at}


@speaker_router.post("/{event_id}/questions", status_code=201)
async def submit_speaker_question(event_id: str, data: SpeakerQuestionCreate, db: AsyncSession = Depends(get_db)):
    from .experience import _guest_by_token
    event = await _speaker_event(event_id, db)
    if (event.setup_preferences or {}).get("speaker_questions_anonymous_only"):
        data.anonymous = True
    guest = await _guest_by_token(event_id, data.token, db)
    if guest.rsvp_status != "confirmed":
        raise HTTPException(403, "Confirm your registration before asking a speaker")
    # Stable retries without retaining guest identity on anonymous records.
    question_id = str(uuid.uuid5(uuid.NAMESPACE_URL, f"speaker-question:{event_id}:{guest.id}:{data.request_id}"))
    existing = await db.get(SpeakerQuestion, question_id)
    if existing:
        if (existing.body, existing.speaker_id, existing.anonymous) != (data.body, data.speaker_id, data.anonymous):
            raise HTTPException(409, "This request was already used. Start a new question.")
        return {"id": existing.id, "status": "received"}
    speaker = None
    if data.speaker_id:
        speaker = await _get_speaker(event_id, data.speaker_id, db)
        if not speaker.is_active:
            raise HTTPException(400, "Please choose an active speaker")
    identity = hashlib.sha256(f"{event.id}:{guest.id}".encode()).hexdigest()
    if not await ratelimit._hit(f"rl:speaker-question:{identity}:{int(time.time())//3600}", 20, 3600, fail_closed=True):
        raise HTTPException(429, "You have sent several questions. Please try again later.")
    row = SpeakerQuestion(id=question_id, event_id=event.id, speaker_id=speaker.id if speaker else None,
        speaker_name=speaker.name if speaker else None, anonymous=data.anonymous, body=data.body,
        guest_id=None if data.anonymous else guest.id,
        submitted_name=None if data.anonymous else (" ".join(v for v in [guest.first_name, guest.last_name] if v).strip() or "Guest"))
    db.add(row)
    try:
        await db.commit()
    except IntegrityError:
        await db.rollback()
        existing = await db.get(SpeakerQuestion, question_id)
        if not existing or (existing.body, existing.speaker_id, existing.anonymous) != (data.body, data.speaker_id, data.anonymous):
            raise HTTPException(409, "This request was already used. Please retry with a new question.")
    return {"id": question_id, "status": "received"}


@router.get("/{event_id}/speakers/questions")
async def list_speaker_questions(event_id: str, status: Literal["new", "reviewed", "answered"] | None = None,
    speaker_id: str | None = None, search: str = Query(default="", max_length=200),
    offset: int = Query(default=0, ge=0), limit: int = Query(default=100, ge=1, le=200), oldest_first: bool = False,
    db: AsyncSession = Depends(get_db), _: User = Depends(require_paid_event_admin)):
    await _speaker_event(event_id, db)
    criteria = [SpeakerQuestion.event_id == event_id]
    if status: criteria.append(SpeakerQuestion.status == status)
    if speaker_id in ("participants", "event_team"): criteria.append(SpeakerQuestion.recipient_type == speaker_id)
    elif speaker_id == "any": criteria.extend([SpeakerQuestion.speaker_id.is_(None), SpeakerQuestion.recipient_type == "speakers"])
    elif speaker_id: criteria.append(SpeakerQuestion.speaker_id == speaker_id)
    if search.strip(): criteria.append(SpeakerQuestion.body.icontains(search.strip(), autoescape=True))
    total = await db.scalar(select(func.count()).select_from(SpeakerQuestion).where(*criteria))
    order = SpeakerQuestion.created_at.asc() if oldest_first else SpeakerQuestion.created_at.desc()
    rows = (await db.scalars(select(SpeakerQuestion).where(*criteria).order_by(order, SpeakerQuestion.id).offset(offset).limit(limit))).all()
    return {"items": [_question_out(row) for row in rows], "total": total}


@router.patch("/{event_id}/speakers/questions/{question_id}")
async def review_speaker_question(event_id: str, question_id: str, data: SpeakerQuestionStatus,
    db: AsyncSession = Depends(get_db), _: User = Depends(require_paid_event_admin)):
    row = await db.get(SpeakerQuestion, question_id)
    if not row or row.event_id != event_id:
        raise HTTPException(404, "Question not found")
    row.status = data.status
    await db.commit()
    return _question_out(row)
