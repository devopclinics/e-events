"""Small, atomic activity editor and controls over the existing Live domain.

Only activities explicitly created here use these controls. Legacy activities
remain available in the advanced studio. No schema migration or cross-service DB.
"""
import csv
import io
import secrets
from datetime import datetime, timezone
from typing import Literal
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import Response
from pydantic import BaseModel, ConfigDict, Field, model_validator
from sqlalchemy import func, select, or_
from sqlalchemy.orm import selectinload
from sqlalchemy.ext.asyncio import AsyncSession

from ..auth import Identity, current_identity
from ..database import get_db
from ..models import ActivityParticipant, ActivityQuestion, EngagementActivity, EngagementQnaQuestion, ModerationItem, ParticipantResponse, QuestionOption
from ..realtime import publish
from ..schemas import ActivityOut, DisplayCreate, DisplayControlUpdate
from .activities import _fetch_activity
from .participate import _compute_results

router = APIRouter(prefix='/api/engagement/v1/workspace', tags=['simple-workspace'])
KINDS = {'single': ('poll', 'single_choice'), 'multiple': ('poll', 'multiple_choice'),
         'rating': ('rating', 'rating_5'), 'text': ('feedback', 'long_text'),
         'word': ('word_cloud', 'word_cloud'), 'qna': ('q_and_a', None), 'quiz': ('quiz', 'single_choice')}


def permissions(identity):
    staff = identity.identity_kind == 'staff'
    admin = staff and identity.role in ('owner', 'admin')
    presenter = staff and ('control' in identity.capabilities or admin)
    speaker = identity.identity_kind == 'speaker' and identity.role == 'speaker' and 'prepare' in identity.capabilities
    if not staff and not speaker:
        raise HTTPException(403, 'Team access required')
    return {'prepare': admin or presenter or speaker, 'control': presenter or speaker,
            'moderate': admin or (staff and 'moderate' in identity.capabilities), 'share': admin,
            'speaker': speaker}


def require_permission(identity, name):
    if not permissions(identity).get(name):
        raise HTTPException(403, 'Your team link does not allow this action')


def activity_scope(identity, activity):
    if identity.identity_kind == 'speaker' and activity.id not in identity.allowed_activity_ids and not (
            activity.created_by == identity.subject and (activity.config or {}).get('simple_workspace')):
        raise HTTPException(404, 'Activity not assigned to or created by this speaker')


async def owned(activity_id, identity, db, lock=False):
    permissions(identity)
    statement = select(EngagementActivity).where(EngagementActivity.id == activity_id,
        EngagementActivity.event_id == identity.event_id, EngagementActivity.org_id == identity.org_id)
    if lock:
        statement = statement.with_for_update()
    activity = await db.scalar(statement.options(selectinload(EngagementActivity.questions).selectinload(ActivityQuestion.options)))
    if not activity:
        raise HTTPException(404, 'Activity not found')
    activity_scope(identity, activity)
    return activity


def simple(activity):
    if not (activity.config or {}).get('simple_workspace'):
        raise HTTPException(409, 'Use the advanced studio for this activity')


class DraftIn(BaseModel):
    title: str = Field(min_length=1, max_length=255)
    phase: Literal['before', 'during', 'after'] = 'during'
    kind: Literal['single', 'multiple', 'rating', 'text', 'word', 'qna', 'quiz'] = 'single'
    prompt: str = Field(default='', max_length=5000)
    options: list[str] = Field(default_factory=list, max_length=12)
    correct_index: int = Field(default=0, ge=0, le=11)
    presenter_notes: str = Field(default='', max_length=3000)
    availability: Literal['manual', 'scheduled'] = 'manual'
    opens_at: datetime | None = None
    closes_at: datetime | None = None
    timezone: str = Field(default='UTC', max_length=80)
    expected_revision: int = Field(default=0, ge=0)

    @model_validator(mode='after')
    def validate_draft(self):
        if not self.title.strip():
            raise ValueError('Give the activity a name')
        if any(len(x) > 500 for x in self.options):
            raise ValueError('Each answer choice must be 500 characters or fewer')
        for value in (self.opens_at, self.closes_at):
            if value and (value.tzinfo is None or value.utcoffset() is None):
                raise ValueError('Availability dates must include a timezone')
        try:
            ZoneInfo(self.timezone)
        except ZoneInfoNotFoundError:
            raise ValueError('Choose a valid event timezone')
        return self


class CommandIn(BaseModel):
    action: Literal['open', 'close', 'publish', 'unpublish']
    expected_revision: int = Field(ge=0)


def validate_ready(config):
    draft = config['simple_draft']
    kind = config['simple_kind']
    if not draft['prompt'].strip():
        raise HTTPException(422, 'Add the question before publishing or opening responses')
    if kind in ('single', 'multiple', 'quiz'):
        options = draft['options']
        if len(options) < 2 or any(not x.strip() for x in options):
            raise HTTPException(422, 'Complete at least two answer choices')
        if len({x.strip().casefold() for x in options}) != len(options):
            raise HTTPException(422, 'Answer choices must be different')
        if kind == 'quiz' and draft['correct_index'] >= len(options):
            raise HTTPException(422, 'Choose a correct answer')


def check_revision(activity, expected):
    if (activity.config or {}).get('simple_revision', 0) != expected:
        raise HTTPException(409, 'Someone changed this activity. Reload it before saving your changes.')


def draft_config(body):
    return body.model_dump(mode='json', exclude={'expected_revision', 'title', 'phase', 'kind'})


async def materialize(activity, db):
    """Publish one immutable question only after readiness validation."""
    validate_ready(activity.config)
    if activity.type == 'q_and_a':
        activity.description = activity.config['simple_draft']['prompt'].strip()
        return
    if activity.questions:
        return
    draft = activity.config['simple_draft']
    question = ActivityQuestion(activity_id=activity.id, question_type=KINDS[activity.config['simple_kind']][1],
        prompt=draft['prompt'].strip(), sequence=0, required=True, config={'points': 100} if activity.type == 'quiz' else {})
    db.add(question)
    await db.flush()
    for i, label in enumerate(draft['options'] if activity.config['simple_kind'] in ('single', 'multiple', 'quiz') else []):
        db.add(QuestionOption(question_id=question.id, label=label.strip(), sequence=i,
            is_correct=(i == draft['correct_index']) if activity.type == 'quiz' else None))
    await db.flush()
    await db.refresh(activity, ['questions'])


def open_activity(activity, now):
    for question in activity.questions:
        if question.status == 'active':
            question.live_state = 'open'
            question.config = {**(question.config or {}), 'opened_at': now.isoformat()}
    question = next((q for q in activity.questions if q.status == 'active'), None)
    activity.status = 'live'
    activity.config = {**activity.config, 'show_mode': 'manual', 'current_question_id': question.id if question else None,
                       'simple_opened_at': now.isoformat()}


def close_activity(activity):
    for question in activity.questions:
        if question.live_state == 'open':
            question.live_state = 'closed'
    activity.status = 'closed'


def window_dates(config):
    draft = config['simple_draft']
    try:
        start, end = (datetime.fromisoformat(draft[k].replace('Z', '+00:00')) for k in ('opens_at', 'closes_at'))
    except (ValueError, TypeError, AttributeError):
        raise HTTPException(422, 'Set both opening and closing dates')
    if start.tzinfo is None or end.tzinfo is None or end <= start:
        raise HTTPException(422, 'Closing time must be after opening time, with a timezone')
    return start, end


async def schedule_tick(db, now=None):
    now = now or datetime.now(timezone.utc)
    rows = (await db.scalars(select(EngagementActivity).where(
        EngagementActivity.config['simple_schedule_active'].as_boolean().is_(True),
        EngagementActivity.status.in_(('scheduled', 'live', 'paused')),
    ).options(selectinload(EngagementActivity.questions)).with_for_update(skip_locked=True))).all()
    changes = []
    for activity in rows:
        if not activity.config.get('simple_workspace'):
            continue
        start, end = window_dates(activity.config)
        if now >= end:
            close_activity(activity)
        elif now >= start and activity.status == 'scheduled':
            open_activity(activity, now)
        else:
            continue
        activity.config = {**activity.config, 'simple_revision': activity.config.get('simple_revision', 0) + 1}
        changes.append((activity.id, activity.status))
    await db.commit()
    for activity_id, status in changes:
        await publish(activity_id, 'activity.status_changed', {'status': status})
    return changes


@router.get('')
async def workspace(identity: Identity = Depends(current_identity), db: AsyncSession = Depends(get_db)):
    access = permissions(identity)
    statement = select(EngagementActivity).where(EngagementActivity.org_id == identity.org_id,
        EngagementActivity.event_id == identity.event_id, EngagementActivity.status != 'archived')
    if access['speaker']:
        statement = statement.where(or_(EngagementActivity.id.in_(identity.allowed_activity_ids),
            (EngagementActivity.created_by == identity.subject) & EngagementActivity.config['simple_workspace'].as_boolean().is_(True)))
    activities = list((await db.scalars(statement.order_by(EngagementActivity.created_at))).all())
    ids = [a.id for a in activities]
    counts = dict((await db.execute(select(ParticipantResponse.activity_id, func.count()).where(
        ParticipantResponse.activity_id.in_(ids)).group_by(ParticipantResponse.activity_id))).all()) if ids else {}
    return {'event_id': identity.event_id, 'permissions': access, 'activities': [
        {'id': a.id, 'title': a.title, 'type': a.type, 'status': a.status,
         'phase': a.config.get('simple_phase', 'during'), 'kind': a.config.get('simple_kind'),
         'simple': bool(a.config.get('simple_workspace')), 'revision': a.config.get('simple_revision', 0),
         'response_count': counts.get(a.id, 0), 'game_group': a.config.get('game_group'),
         'game_round': a.config.get('game_round'), 'discussion_only': bool(a.config.get('discussion_only'))} for a in activities]}


@router.post('/drafts', response_model=ActivityOut, status_code=201)
async def create_draft(body: DraftIn, identity: Identity = Depends(current_identity), db: AsyncSession = Depends(get_db)):
    require_permission(identity, 'prepare')
    activity = EngagementActivity(org_id=identity.org_id, event_id=identity.event_id,
        title=body.title.strip(), type=KINDS[body.kind][0], created_by=identity.subject, config={
            'simple_workspace': True, 'allow_optional_name': True, 'simple_phase': body.phase, 'simple_kind': body.kind,
            'simple_draft': draft_config(body), 'simple_revision': 1, 'anonymous': True,
            'moderation_enabled': True, 'profanity_filtering': True, 'allow_guest_participation': True,
            'allow_answer_changes': False, 'live_results_enabled': False, 'leaderboard_enabled': False,
            'auto_start_enabled': False, 'auto_close_enabled': False, 'show_automation_enabled': False,
            'display_scene': 'welcome', 'display_token': secrets.token_urlsafe(24)})
    db.add(activity)
    await db.commit()
    return await _fetch_activity(activity.id, db)


@router.get('/activities/{activity_id}', response_model=ActivityOut)
async def get_activity(activity_id: str, identity: Identity = Depends(current_identity), db: AsyncSession = Depends(get_db)):
    activity = await owned(activity_id, identity, db)
    simple(activity)
    return activity


@router.put('/activities/{activity_id}', response_model=ActivityOut)
async def save_draft(activity_id: str, body: DraftIn, identity: Identity = Depends(current_identity), db: AsyncSession = Depends(get_db)):
    require_permission(identity, 'prepare')
    activity = await owned(activity_id, identity, db, lock=True)
    simple(activity)
    check_revision(activity, body.expected_revision)
    if activity.status != 'draft' or activity.config.get('simple_published_at'):
        raise HTTPException(409, 'Published questions cannot be edited. Create a new draft instead.')
    if activity.questions:
        raise HTTPException(409, 'This draft has published question data. Use the advanced studio.')
    activity.title = body.title.strip()
    activity.type = KINDS[body.kind][0]
    activity.config = {**activity.config, 'simple_phase': body.phase, 'simple_kind': body.kind,
        'simple_draft': draft_config(body), 'simple_revision': body.expected_revision + 1}
    await db.commit()
    return await _fetch_activity(activity.id, db)


@router.post('/activities/{activity_id}/command', response_model=ActivityOut)
async def command(activity_id: str, body: CommandIn, identity: Identity = Depends(current_identity), db: AsyncSession = Depends(get_db)):
    require_permission(identity, 'control')
    activity = await owned(activity_id, identity, db, lock=True)
    simple(activity)
    check_revision(activity, body.expected_revision)
    if activity.config.get('discussion_only') and body.action in ('open', 'publish'):
        raise HTTPException(409, 'Discussion screens are display only. Use Show on projector.')
    now = datetime.now(timezone.utc)
    config = dict(activity.config)
    if body.action == 'unpublish':
        if activity.status != 'scheduled':
            raise HTTPException(409, 'Only an activity that has not opened can be unscheduled')
        activity.status = 'draft'
        # Once published the question remains immutable; unscheduling must not
        # remove options or answers. It can be reopened or archived in Advanced.
        config['simple_schedule_active'] = False
    elif body.action == 'close':
        if activity.status not in ('live', 'paused'):
            raise HTTPException(409, 'Responses are not open')
        close_activity(activity)
        config['simple_schedule_active'] = False
    else:
        if activity.status not in ('draft', 'scheduled', 'closed', 'paused', 'completed'):
            raise HTTPException(409, 'This activity is already open')
        await materialize(activity, db)
        config['simple_published_at'] = config.get('simple_published_at') or now.isoformat()
        activity.config = config
        if body.action == 'publish':
            if config['simple_draft']['availability'] != 'scheduled':
                raise HTTPException(422, 'Choose an availability window in Prepare')
            start, end = window_dates(config)
            if end <= now:
                raise HTTPException(422, 'The closing time must be in the future')
            activity.status = 'scheduled'
            config['simple_schedule_active'] = True
            activity.config = config
            if start <= now:
                open_activity(activity, now)
                config = dict(activity.config)
        else:
            config['simple_schedule_active'] = False
            activity.config = config
            open_activity(activity, now)
            config = dict(activity.config)
    activity.config = {**config, 'simple_revision': body.expected_revision + 1}
    await db.commit()
    await publish(activity.id, 'activity.status_changed', {'status': activity.status})
    await publish(activity.id, 'question.changed', {'question_id': activity.config.get('current_question_id')})
    return await _fetch_activity(activity.id, db)


class AdvanceIn(BaseModel):
    action: Literal['start', 'next']
    display_id: str
    target_activity_id: str
    expected_revision: int = Field(ge=0)
    expected_target_revision: int = Field(ge=0)


@router.post('/activities/{activity_id}/advance', response_model=ActivityOut)
async def advance_activity(activity_id: str, body: AdvanceIn, identity: Identity = Depends(current_identity), db: AsyncSession = Depends(get_db)):
    require_permission(identity, 'control')
    from ..models import LiveDisplay
    from ..realtime import publish_display
    from .operations import _take_manual_display_control
    display = await db.scalar(select(LiveDisplay).where(LiveDisplay.id == body.display_id,
        LiveDisplay.event_id == identity.event_id, LiveDisplay.org_id == identity.org_id,
        LiveDisplay.status == 'active').with_for_update())
    if not display:
        raise HTTPException(404, 'Choose an event projector')
    current = await owned(activity_id, identity, db, lock=True)
    target = current if body.target_activity_id == activity_id else await owned(body.target_activity_id, identity, db, lock=True)
    simple(current); simple(target)
    check_revision(current, body.expected_revision); check_revision(target, body.expected_target_revision)
    game = current.config.get('game_group')
    discussion = bool(current.config.get('discussion_only'))
    if not game and not discussion:
        raise HTTPException(409, 'This activity uses the standard presenter controls')
    if body.action == 'start':
        if target.id != current.id or discussion:
            raise HTTPException(422, 'Choose the current game round to start')
    else:
        if target.id == current.id:
            raise HTTPException(422, 'Choose the next round')
        statement = select(EngagementActivity).where(EngagementActivity.event_id == identity.event_id,
            EngagementActivity.org_id == identity.org_id, EngagementActivity.status != 'archived')
        siblings = list((await db.scalars(statement.order_by(EngagementActivity.created_at, EngagementActivity.id))).all())
        if game:
            siblings = sorted([a for a in siblings if a.config.get('game_group') == game], key=lambda a: (a.config.get('game_round', 0), a.id))
            if not current.config.get('simple_published_at'):
                raise HTTPException(409, 'Start the current round first')
        else:
            siblings = [a for a in siblings if a.config.get('discussion_only')]
        ids = [a.id for a in siblings]
        index = ids.index(current.id) if current.id in ids else -1
        if index < 0 or index + 1 >= len(ids) or ids[index + 1] != target.id:
            raise HTTPException(409, 'Choose the next item in this game or discussion set')
    if target.status not in ('draft', 'scheduled', 'live', 'paused', 'closed', 'completed'):
        raise HTTPException(409, 'This item is not available to present')
    validate_ready(target.config)
    now = datetime.now(timezone.utc)
    if not target.config.get('discussion_only'):
        await materialize(target, db)
        if target.status != 'live':
            open_activity(target, now)
        target.config = {**target.config, 'simple_schedule_active': False,
            'simple_published_at': target.config.get('simple_published_at') or now.isoformat(),
            'simple_revision': body.expected_target_revision + 1}
    if target.id != current.id and current.status in ('live', 'paused'):
        close_activity(current)
        current.config = {**current.config, 'simple_schedule_active': False, 'simple_revision': body.expected_revision + 1}
    _take_manual_display_control(display, {'scene', 'assigned_activity_id'})
    is_discussion = bool(target.config.get('discussion_only'))
    display.scene = 'announcement' if is_discussion else 'question'
    display.assigned_activity_id = None if is_discussion else target.id
    display.assigned_session_id = None
    display.assigned_workflow_run_id = None
    draft = target.config['simple_draft']
    question_id = target.config.get('current_question_id') if not is_discussion else None
    display.settings = {**(display.settings or {}), 'control_mode': 'manual', 'follow_activity': False,
        'auto_follow_program': False, 'discussion_mode': is_discussion,
        'title': target.title.split(' · ', 1)[-1] if is_discussion else target.title,
        'message': draft['prompt'] if is_discussion else '', 'subtitle': draft.get('presenter_notes', '') if is_discussion else '',
        'kicker': 'Let’s discuss' if is_discussion else None, 'workspace_feature_id': None,
        'results_frozen': False, 'results_snapshot': None, 'results_question_id': question_id,
        'results_question_ids': [question_id] if question_id else [], 'results_mode': 'current'}
    await db.commit()
    for activity in {current.id: current, target.id: target}.values():
        await publish(activity.id, 'activity.status_changed', {'status': activity.status})
        await publish(activity.id, 'question.changed', {'question_id': activity.config.get('current_question_id')})
    await publish_display(display.id, 'display.changed', {'scene': display.scene})
    return await _fetch_activity(target.id, db)


@router.get('/activities/{activity_id}/answers')
async def answers(activity_id: str, identity: Identity = Depends(current_identity), db: AsyncSession = Depends(get_db)):
    activity = await owned(activity_id, identity, db)
    simple(activity)
    # No registration identity is joined; names are explicit per submission.
    responses = list((await db.scalars(select(ParticipantResponse).where(
        ParticipantResponse.activity_id == activity.id).order_by(ParticipantResponse.submitted_at.desc()).limit(2000))).all())
    moderation = list((await db.scalars(select(ModerationItem).where(ModerationItem.activity_id == activity.id)
        .order_by(ModerationItem.created_at.desc()).limit(2000))).all())
    qna = list((await db.scalars(select(EngagementQnaQuestion).where(EngagementQnaQuestion.activity_id == activity.id)
        .order_by(EngagementQnaQuestion.created_at.asc(), EngagementQnaQuestion.id))).all())
    from ..models import ResponseOptionSelection
    selections = list((await db.execute(select(ResponseOptionSelection.response_id, QuestionOption.label)
        .join(QuestionOption, QuestionOption.id == ResponseOptionSelection.option_id)
        .where(ResponseOptionSelection.response_id.in_([r.id for r in responses]))
        .order_by(ResponseOptionSelection.sequence))).all()) if responses else []
    choices = {}
    for rid, label in selections:
        choices.setdefault(rid, []).append(label)
    names = {r.id: r.submitted_name for r in responses}
    return {'results': (await _compute_results(activity, db)).model_dump(),
        'responses': [{'id': r.id, 'answer': r.answer_value, 'question_id': r.question_id, 'submitted_name': r.submitted_name, 'selected_options': choices.get(r.id, [])} for r in responses],
        'moderation': [{'id': m.id, 'text': m.content, 'status': m.status, 'submitted_name': names.get(m.response_id)} for m in moderation],
        'qna': [{'id': q.id, 'text': q.text, 'status': q.status, 'submitted_name': q.submitted_name} for q in qna],
        'limit': 2000, 'anonymous_default': True}


@router.get('/activities/{activity_id}/export.csv')
async def export_answers(activity_id: str, identity: Identity = Depends(current_identity), db: AsyncSession = Depends(get_db)):
    data = await answers(activity_id, identity, db)
    activity = await owned(activity_id, identity, db)
    output = io.StringIO()
    writer = csv.writer(output)
    def safe(value):
        value = str(value if value is not None else '')
        return "'" + value if value.lstrip().startswith(('=', '+', '-', '@')) else value
    labels = {o.id: o.label for q in activity.questions for o in q.options}
    writer.writerow(['Question', 'Answer', 'Name (optional)', 'Review status'])
    question_labels = {q.id: q.prompt for q in activity.questions}
    from ..models import ResponseOptionSelection
    selections = list((await db.execute(select(ResponseOptionSelection.response_id, ResponseOptionSelection.option_id)
        .where(ResponseOptionSelection.response_id.in_([r['id'] for r in data['responses']])))).all())
    selected = {}
    for rid, oid in selections:
        selected.setdefault(rid, []).append(labels.get(oid, ''))
    for response in data['responses']:
        writer.writerow([safe(question_labels.get(response['question_id'], activity.title)),
            safe('; '.join(selected.get(response['id'], [])) or response['answer']), safe(response.get('submitted_name') or 'Anonymous'), ''])
    for question in data['qna']:
        writer.writerow([safe(activity.config['simple_draft']['prompt']), safe(question['text']), safe(question.get('submitted_name') or 'Anonymous'), question['status']])
    return Response(output.getvalue(), media_type='text/csv', headers={'Content-Disposition': 'attachment; filename="activity-answers.csv"'})


@router.get('/displays')
async def workspace_displays(identity: Identity = Depends(current_identity), db: AsyncSession = Depends(get_db)):
    access = permissions(identity)
    if not (access['control'] or access['moderate']):
        return []
    from ..models import LiveDisplay
    from .operations import _attach_connection_status, _ensure_display_short_codes
    rows = list((await db.scalars(select(LiveDisplay).where(LiveDisplay.event_id == identity.event_id,
        LiveDisplay.org_id == identity.org_id, LiveDisplay.status == 'active').order_by(LiveDisplay.created_at))).all())
    await _ensure_display_short_codes(rows, db)
    await _attach_connection_status(rows)
    return [{'id': d.id, 'name': d.name, 'scene': d.scene, 'short_code': d.short_code,
        'assigned_activity_id': d.assigned_activity_id, 'assigned_session_id': d.assigned_session_id, 'assigned_workflow_run_id': d.assigned_workflow_run_id,
        'connected': d.connected, 'connected_count': d.connected_count,
        'connection_status_available': d.connection_status_available,
        'theme': (d.settings or {}).get('theme', 'aurora'),
        'has_presentation': bool(((d.settings or {}).get('presentation') or {}).get('url')),
        'has_donation': bool((d.settings or {}).get('donation_token'))} for d in rows]


def display_summary(d):
    return {'id': d.id, 'name': d.name, 'scene': d.scene, 'short_code': d.short_code,
        'assigned_activity_id': d.assigned_activity_id, 'assigned_session_id': d.assigned_session_id, 'assigned_workflow_run_id': d.assigned_workflow_run_id,
        'connected': d.connected, 'connected_count': d.connected_count,
        'connection_status_available': d.connection_status_available,
        'theme': (d.settings or {}).get('theme', 'aurora'),
        'has_presentation': bool(((d.settings or {}).get('presentation') or {}).get('url')),
        'has_donation': bool((d.settings or {}).get('donation_token'))}


class WorkspaceDisplayIn(DisplayControlUpdate):
    model_config = ConfigDict(extra='forbid')
    # Accept the null clear sent by already-open workspaces; this cannot assign a session.
    assigned_session_id: None = None


@router.post('/displays', status_code=201)
async def workspace_create_display(body: DisplayCreate, identity: Identity = Depends(current_identity), db: AsyncSession = Depends(get_db)):
    access = permissions(identity)
    from .operations import create_display, _new_display_short_code, _attach_connection_status
    if access['share']:
        return await create_display(body, identity, db)
    if not access['speaker']:
        raise HTTPException(403, 'Organizer or speaker access required to set up a projector')
    if body.assigned_session_id or body.scene not in ('welcome', 'join', 'break'):
        raise HTTPException(422, 'Create a welcome, join or break screen; select an activity afterward')
    if body.assigned_activity_id:
        await owned(body.assigned_activity_id, identity, db)
    from ..models import LiveDisplay
    safe_settings = {key: value for key, value in body.settings.model_dump(mode='json', exclude_none=True).items()
        if key in ('theme', 'event_name', 'motion', 'safe_area', 'show_reactions')}
    display = LiveDisplay(org_id=identity.org_id, event_id=identity.event_id, name=body.name,
        display_code=secrets.token_urlsafe(8), short_code=_new_display_short_code(), access_token=secrets.token_urlsafe(32),
        assigned_activity_id=body.assigned_activity_id, scene=body.scene,
        settings={**safe_settings, 'control_mode': 'manual', 'follow_activity': False, 'auto_follow_program': False})
    db.add(display)
    await db.commit()
    await db.refresh(display)
    await _attach_connection_status([display])
    return display_summary(display)


@router.patch('/displays/{display_id}')
async def workspace_control_display(display_id: str, body: WorkspaceDisplayIn, identity: Identity = Depends(current_identity), db: AsyncSession = Depends(get_db)):
    require_permission(identity, 'control')
    from .operations import control_display, _attach_connection_status, _take_manual_display_control
    if not permissions(identity)['speaker']:
        return await control_display(display_id, body, identity, db)
    if body.scene not in ('welcome', 'join', 'break', 'question', 'results', 'word_cloud', 'q_and_a', 'announcement'):
        raise HTTPException(422, 'Choose a supported activity or welcome screen')
    activity = await owned(body.assigned_activity_id, identity, db) if body.assigned_activity_id else None
    if activity:
        simple(activity)
    if body.scene in ('question', 'results', 'word_cloud', 'q_and_a') and (not activity or not activity.config.get('simple_published_at')):
        raise HTTPException(409, 'Open or publish your activity before showing it')
    values = body.settings.model_dump(mode='json', exclude_unset=True) if body.settings else {}
    allowed = {'control_mode', 'follow_activity', 'auto_follow_program', 'event_name', 'title', 'message',
        'workspace_feature_id', 'results_frozen', 'results_snapshot', 'results_question_id', 'results_question_ids', 'results_mode'}
    if set(values) - allowed or values.get('results_snapshot') is not None:
        raise HTTPException(422, 'These display settings are not available from a speaker link')
    question_ids = {q.id for q in activity.questions} if activity else set()
    selectors = set(values.get('results_question_ids') or []) | ({values['results_question_id']} if values.get('results_question_id') else set())
    if activity and not selectors.issubset(question_ids):
        raise HTTPException(404, 'Question not found in your activity')
    if not activity:
        values.update(results_question_id=None, results_question_ids=[])
    from ..models import LiveDisplay
    from ..realtime import publish_display
    display = await db.scalar(select(LiveDisplay).where(LiveDisplay.id == display_id,
        LiveDisplay.event_id == identity.event_id, LiveDisplay.org_id == identity.org_id,
        LiveDisplay.status == 'active').with_for_update())
    if not display:
        raise HTTPException(404, 'Choose an event display')
    _take_manual_display_control(display, {'scene', 'assigned_activity_id'})
    display.scene = body.scene
    display.assigned_activity_id = activity.id if activity else None
    display.assigned_session_id = None
    display.assigned_workflow_run_id = None
    display.settings = {**(display.settings or {}), **values, 'control_mode': 'manual',
        'follow_activity': False, 'auto_follow_program': False, 'workspace_feature_id': None,
        'results_frozen': False, 'results_snapshot': None}
    await db.commit()
    await db.refresh(display)
    await publish_display(display.id, 'display.changed', {'scene': display.scene})
    await _attach_connection_status([display])
    return display_summary(display)


class ReviewIn(BaseModel):
    source: Literal['text', 'qna']
    item_id: str = Field(min_length=1, max_length=64)
    action: Literal['approve', 'hide', 'feature', 'answered']
    display_id: str | None = None


@router.post('/activities/{activity_id}/review')
async def review(activity_id: str, body: ReviewIn, identity: Identity = Depends(current_identity), db: AsyncSession = Depends(get_db)):
    access = permissions(identity)
    allowed = access['moderate'] or access['speaker'] or (body.source == 'qna' and access['control'])
    if not allowed:
        raise HTTPException(403, 'Your team link does not allow this question action')
    activity = await owned(activity_id, identity, db, lock=True)
    simple(activity)
    from ..models import LiveDisplay
    from ..realtime import publish_display
    model = ModerationItem if body.source == 'text' else EngagementQnaQuestion
    item = await db.scalar(select(model).where(model.id == body.item_id, model.activity_id == activity.id).with_for_update())
    if not item:
        raise HTTPException(404, 'Response not found')
    changed_displays = []
    if body.action == 'feature':
        if body.source == 'text' and item.status != 'approved':
            raise HTTPException(409, 'Approve this response before featuring it')
        display = await db.scalar(select(LiveDisplay).where(LiveDisplay.id == body.display_id,
            LiveDisplay.event_id == identity.event_id, LiveDisplay.org_id == identity.org_id,
            LiveDisplay.status == 'active').with_for_update())
        if not display:
            raise HTTPException(404, 'Choose an event display')
        text = item.content if body.source == 'text' else item.text
        response = await db.get(ParticipantResponse, item.response_id) if body.source == 'text' else item
        name = response.submitted_name if response else None
        display.scene = 'announcement'
        display.assigned_activity_id = activity.id
        display.assigned_workflow_run_id = None
        display.settings = {**(display.settings or {}), 'control_mode': 'manual', 'follow_activity': False,
            'auto_follow_program': False, 'message': text, 'kicker': ('Response from ' + name) if name else 'Anonymous response',
            'subtitle': 'Audience question' if body.source == 'qna' else 'Selected by the event team', 'workspace_feature_id': item.id}
        if body.source == 'qna' and item.status != 'answered':
            item.status = 'featured'
        changed_displays.append(display.id)
    elif body.action == 'approve':
        item.status = 'approved'
    elif body.action == 'answered':
        if body.source != 'qna':
            raise HTTPException(422, 'Only audience questions can be marked answered')
        item.status = 'answered'
    else:
        if body.source == 'text':
            item.status = 'rejected'
        elif item.status == 'featured':
            item.status = 'open'
        # Retract copies from every event display currently featuring this
        # exact item, never unrelated channels or an unrelated newer feature.
        displays = list((await db.scalars(select(LiveDisplay).where(
            LiveDisplay.event_id == identity.event_id, LiveDisplay.org_id == identity.org_id,
            LiveDisplay.settings['workspace_feature_id'].as_string() == item.id).with_for_update())).all())
        for display in displays:
            display.scene = 'welcome'
            display.assigned_activity_id = None
            display.assigned_workflow_run_id = None
            display.settings = {**display.settings, 'message': '', 'workspace_feature_id': None,
                'follow_activity': False, 'auto_follow_program': False, 'control_mode': 'manual'}
            changed_displays.append(display.id)
    await db.commit()
    for display_id in changed_displays:
        await publish_display(display_id, 'display.changed', {})
    await publish(activity.id, 'qna.moderated' if body.source == 'qna' else 'moderation.changed', {})
    return {'id': item.id, 'status': item.status}


class SpeakerQuestionDisplayIn(BaseModel):
    token: str = Field(min_length=1, max_length=10000)
    display_id: str | None = None


@router.post('/speaker-question-display')
async def speaker_question_display(body: SpeakerQuestionDisplayIn, identity: Identity = Depends(current_identity), db: AsyncSession = Depends(get_db)):
    access = permissions(identity)
    if not (access['control'] or access['moderate']):
        raise HTTPException(403, 'Presenter or moderator access required')
    import jwt
    from ..config import settings
    from ..models import LiveDisplay
    from ..realtime import publish_display
    try:
        proof = jwt.decode(body.token, settings.internal_service_token, algorithms=['HS256'],
            issuer='guesthub', audience='engagement-question')
    except jwt.PyJWTError:
        raise HTTPException(403, 'Question display access expired. Please retry.')
    if proof.get('event_id') != identity.event_id or proof.get('org_id') != identity.org_id:
        raise HTTPException(404, 'Question not found for this event')
    if access['speaker'] and proof.get('operator_subject') != identity.subject:
        raise HTTPException(403, 'This question is not assigned to your speaker link')
    marker = 'speaker:' + proof['question_id']
    if proof.get('action') == 'hide':
        rows = list((await db.scalars(select(LiveDisplay).where(LiveDisplay.event_id == identity.event_id,
            LiveDisplay.org_id == identity.org_id, LiveDisplay.settings['workspace_feature_id'].as_string() == marker).with_for_update())).all())
        for display in rows:
            display.scene = 'welcome'
            display.assigned_activity_id = None
            display.assigned_workflow_run_id = None
            display.settings = {**display.settings, 'message': '', 'workspace_feature_id': None,
                'follow_activity': False, 'auto_follow_program': False, 'control_mode': 'manual'}
    elif proof.get('action') == 'show':
        display = await db.scalar(select(LiveDisplay).where(LiveDisplay.id == body.display_id,
            LiveDisplay.org_id == identity.org_id, LiveDisplay.event_id == identity.event_id,
            LiveDisplay.status == 'active').with_for_update())
        if not display:
            raise HTTPException(404, 'Choose an event display')
        display.scene = 'announcement'
        display.assigned_activity_id = None
        display.assigned_workflow_run_id = None
        display.settings = {**(display.settings or {}), 'control_mode': 'manual', 'follow_activity': False,
            'auto_follow_program': False, 'message': proof['text'], 'kicker': ('Question from ' + proof['submitted_name']) if proof.get('submitted_name') else 'Anonymous question',
            'subtitle': 'For ' + (proof.get('recipient_label') or proof.get('speaker') or 'the speakers'), 'workspace_feature_id': marker}
        rows = [display]
    else:
        raise HTTPException(422, 'Unknown display action')
    await db.commit()
    for display in rows:
        await publish_display(display.id, 'display.changed', {})
    return {'updated': [d.id for d in rows]}

class ProgrammeDisplayIn(BaseModel):
    model_config = ConfigDict(extra='forbid')
    source_step_id: str | None = None


@router.post('/displays/{display_id}/programme')
async def show_programme_item(display_id: str, body: ProgrammeDisplayIn, identity: Identity = Depends(current_identity), db: AsyncSession = Depends(get_db)):
    require_permission(identity, 'control')
    if permissions(identity)['speaker']:
        raise HTTPException(403, 'Organizer programme control is required')
    from ..models import LiveDisplay, ProgramSession
    from .operations import _attach_connection_status
    from ..realtime import publish_display
    display = await db.scalar(select(LiveDisplay).where(LiveDisplay.id == display_id, LiveDisplay.event_id == identity.event_id, LiveDisplay.org_id == identity.org_id, LiveDisplay.status == 'active').with_for_update())
    if not display: raise HTTPException(404, 'Choose an event display')
    if body.source_step_id:
        session = await db.scalar(select(ProgramSession).where(ProgramSession.source_step_id == body.source_step_id, ProgramSession.event_id == identity.event_id, ProgramSession.org_id == identity.org_id, ProgramSession.status == 'published'))
        if not session: raise HTTPException(404, 'Published programme item not found')
    display.scene = 'agenda'
    display.assigned_session_id = body.source_step_id
    display.assigned_activity_id = None
    display.assigned_workflow_run_id = None
    display.settings = {**(display.settings or {}), 'title': '', 'agenda': [], 'control_mode': 'manual', 'follow_activity': False, 'auto_follow_program': False, 'results_frozen': False, 'results_snapshot': None}
    await db.commit();await db.refresh(display)
    await publish_display(display.id, 'display.changed', {'scene': 'agenda'})
    await _attach_connection_status([display])
    return display_summary(display)
