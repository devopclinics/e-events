"""Small published-programme editor used by the Live control room."""
import hashlib
import json
from datetime import datetime
from types import SimpleNamespace
from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, ConfigDict, Field, field_validator
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from ..auth import require_event_admin, require_event_member
from ..database import get_db
from ..models import Event, ExperienceWorkflow, ExperienceStep, ExperienceEvent, User
from ..services.experience import load_workflow
from ..services.engagement_sync_outbox import _snapshot, _session_source, queue_workflow_sync
from ..timeutil import resolve_tz, to_event_local
from ..entitlements import assert_feature_allowed

router = APIRouter()


def revision(step):
    value = [step.id, step.title, step.description, step.config, step.updated_at, step.starts_offset_seconds, step.duration_seconds]
    return hashlib.sha256(json.dumps(value, sort_keys=True, default=str).encode()).hexdigest()


def item_out(event, workflow, step):
    data = _snapshot(event, workflow, step, workflow.status)
    return {**data, 'id': step.id, 'revision': revision(step), 'editable': step.type == 'custom' and step.is_segment and not step.required and not step.blocks_checkin}


async def published(event_id, db):
    event = await db.get(Event, event_id)
    if not event or not event.experience_enabled or not event.live_program_enabled:
        raise HTTPException(404, 'Published programme is unavailable for this event')
    assert_feature_allowed(event, 'experience_enabled')
    workflow = await db.scalar(select(ExperienceWorkflow).where(ExperienceWorkflow.event_id == event_id, ExperienceWorkflow.status == 'published'))
    if not workflow:
        raise HTTPException(404, 'Publish a programme in Experience first')
    loaded = await load_workflow(workflow.id, db)
    return event, loaded


@router.get('/{event_id}/live-programme')
async def get_programme(event_id: str, db: AsyncSession = Depends(get_db), user: User = Depends(require_event_member)):
    event, workflow = await published(event_id, db)
    items = [item_out(event, workflow, step) for step in workflow.steps if step.enabled and step.is_segment]
    items.sort(key=lambda item: (item['starts_at'] or '', item['sort_order']))
    return {'workflow_id': workflow.id, 'name': workflow.name, 'timezone': event.timezone or 'UTC', 'items': items}


class ProgrammeEdit(BaseModel):
    model_config = ConfigDict(extra='forbid')
    expected_revision: str = Field(min_length=1)
    title: str = Field(min_length=1, max_length=255)
    starts_at: datetime
    ends_at: datetime
    speaker: str = Field(default='', max_length=255)
    description: str = Field(default='', max_length=4000)

    @field_validator('title')
    @classmethod
    def title_not_blank(cls, value):
        if not value.strip(): raise ValueError('Enter a programme title')
        return value.strip()

    @field_validator('starts_at', 'ends_at')
    @classmethod
    def aware(cls, value):
        if value.tzinfo is None: raise ValueError('Programme times must include the event timezone')
        return value


@router.patch('/{event_id}/live-programme/{step_id}')
async def edit_programme_item(event_id: str, step_id: str, body: ProgrammeEdit, db: AsyncSession = Depends(get_db), user: User = Depends(require_event_admin)):
    # Serialize publication and edits at the owning event, then lock the item.
    await db.execute(select(Event.id).where(Event.id == event_id).with_for_update())
    event, workflow = await published(event_id, db)
    step = await db.scalar(select(ExperienceStep).where(ExperienceStep.id == step_id, ExperienceStep.workflow_id == workflow.id).with_for_update().execution_options(populate_existing=True))
    if not step or not step.enabled: raise HTTPException(404, 'Programme item not found')
    before = item_out(event, workflow, step)
    if not before['editable']: raise HTTPException(409, 'This operational step must be edited in Experience')
    if before['revision'] != body.expected_revision: raise HTTPException(409, 'This item changed. Reload the programme before saving.')
    if body.ends_at <= body.starts_at: raise HTTPException(422, 'Finish time must be after start time')
    zone = resolve_tz(event.timezone)
    start, end = body.starts_at.astimezone(zone), body.ends_at.astimezone(zone)
    previous = _session_source(step)
    session = {**previous, 'topic': body.title, 'date': start.date().isoformat(), 'start_time': start.isoformat(), 'end_time': end.isoformat(), 'speaker': body.speaker.strip()}
    if previous.get('speaker') != body.speaker.strip(): session.pop('speaker_id', None)
    step.title = body.title
    step.description = body.description.strip() or None
    step.config = {**(step.config or {}), 'session': session}
    # Dated session metadata preserves pre-event items such as 08:30 breakfast.
    anchor = to_event_local(event.event_date, zone)
    offset = int((start - anchor).total_seconds()) if anchor else -1
    step.starts_offset_seconds = offset if step.starts_offset_seconds is not None and offset >= 0 else None
    step.duration_seconds = int((end - start).total_seconds())
    await db.flush()
    queue_workflow_sync(db, event=event, workflow=SimpleNamespace(id=workflow.id, status=workflow.status, steps=[step]))
    after = item_out(event, workflow, step)
    db.add(ExperienceEvent(event_id=event.id, workflow_id=workflow.id, step_id=step.id, actor_user_id=user.id, event_type='programme_item_updated', source='admin', payload={'before': before, 'after': after, 'editor': 'live_workspace'}))
    await db.commit()
    return after
