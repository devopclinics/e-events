"""Staff-only Junior Programme. Convention admission and dated JP drop-off follow the event schedule."""
from ..services.junior_rooms import support_rooms, staff_rooms
from datetime import datetime, date, timezone
from typing import Literal
from zoneinfo import ZoneInfo
from fastapi import APIRouter, Depends, HTTPException, BackgroundTasks, Query
from pydantic import BaseModel, Field, EmailStr, field_validator
from sqlalchemy import select
from ..database import get_db
from ..auth import require_event_member, _org_role
from ..models import Event, EventUser, User, Guest
from ..services import junior_guests as shared
from ..services import junior_days as days
from ..services import junior_photo_consent as photos
from ..services import junior_safety as safety
from ..services.junior_history import page as history_page,correction_details
from ..services import junior_programme as programme
from ..services import junior_permissions as permissions
from ..services.junior_permissions import can, Role, Grant
from ..services.junior_practice import is_practice
from ..junior_models import (JuniorAudit, JuniorConfig, JuniorChild, JuniorContact, JuniorMovement,
    JuniorOuting, JuniorOutingMember, JuniorNotification, JuniorInventory, JuniorInventoryEntry)

from ..services.junior_scope import enforce as enforce_scope,visible as scope_visible,filter_children
router = APIRouter(prefix='/{event_id}/junior', dependencies=[Depends(enforce_scope)])
Relationship = Literal['parent', 'chaperone', 'adult_sibling']


async def access(event_id, actor, db, *, roles=None, enabled=True, write=True, permission=None):
    event = await safety.lock_event(db, event_id) if write else await db.get(Event, event_id)
    if not event:
        raise HTTPException(404, 'Event not found')
    org_role = await _org_role(actor, event.org_id, db) if not actor.is_platform_superadmin else 'owner'
    eu = await db.scalar(select(EventUser).where(EventUser.event_id == event_id, EventUser.user_id == actor.id))
    config = await db.get(JuniorConfig, event_id)
    admin = org_role in ('owner', 'admin') or bool(eu and eu.event_role == 'manager' and not eu.guest_service_scoped)
    role = permissions.principal((config.staff or {}).get(actor.id) if config and eu else None,admin)
    admin = bool(role and role.admin)
    grant=(config.staff or {}).get(actor.id) if config else None
    if not admin and isinstance(grant,dict) and grant.get('read_only') and write:raise HTTPException(403,'Your Juniors access is read-only')
    if permission is None and roles:
        permission = 'children' if roles==['intake','supervisor'] else 'inventory' if roles==['inventory','supervisor'] else 'volunteers' if roles==['supervisor'] else 'view_children' if 'inventory' not in roles else None
    if not role or (permission and not can(role,permission)):
        raise HTTPException(403, 'Junior Programme permission required')
    if eu and org_role not in ('owner','admin') and eu.access_level == 'view' and write:
        raise HTTPException(403, 'This event access is view-only')
    if enabled and not event.junior_program_enabled:
        raise HTTPException(409, 'Junior Programme is not enabled for this event')
    return event, config, role, admin


def output_child(child, role):
    keys = ('id','guest_id','name','reference','age_group','classroom','location','allergy','accommodation',
            'allergy_cleared','accommodation_cleared','screening_wristband_assigned','version','updated_at','session_id')
    result = {k: getattr(child,k) for k in keys}
    result.update(days.view(child))
    result['photo_consent']=photos.snapshot(getattr(child,'_photo_consent',None))
    result['convention_admitted']=bool(getattr(child,'_convention_admitted',False))
    if can(role,'support'):
        result.update(allergy_notes=child.allergy_notes, accommodation_notes=child.accommodation_notes)
    return result


async def child_for(event_id, child_id, db, lock=False):
    if lock:await db.scalar(select(Event).where(Event.id==event_id).with_for_update().execution_options(populate_existing=True))
    row = select(JuniorChild).where(JuniorChild.id == child_id, JuniorChild.event_id == event_id)
    if lock:
        row = row.with_for_update()
    child = await db.scalar(row)
    event=await db.get(Event,event_id)
    if not child:
        await shared.roster(event,db)
        child=await db.scalar(row)
    if not child:
        raise HTTPException(404, 'Child not found')
    if not scope_visible(child,db):raise HTTPException(404,'Child not found in your assigned classrooms')
    if not await shared.refresh_child(event,child,db):raise HTTPException(409,'This child is no longer linked to an active junior in Guest List')
    await shared.refresh_contacts(event,child,db)
    child._photo_consent=(await photos.records(db,event_id)).get(child.id)
    return child


def check_version(row, version):
    if row.version != version:
        raise HTTPException(409, 'This record changed. Refresh before continuing.')


def tick(child):
    child.version += 1
    child.updated_at = datetime.utcnow()


async def audit(db, event, child, actor, action, *, request_id, before=None, **details):
    await shared.refresh_contacts(event,child,db)
    movement = JuniorMovement(event_id=event.id, child_id=child.id, request_id=request_id,
        action=action, session_id=child.session_id if action not in ('intake','correction','contact','convention_checkin') else None, from_location=before or child.location, to_location=child.location,
        actor_id=actor.id, occurred_at=days.utcnow(),programme_date=(child.programme_date if action not in ('intake','correction','contact','convention_checkin') else None) or days.day(event),wristbands={'screening':bool(child.screening_wristband_assigned),'allergy':bool(child.allergy and child.allergy_cleared),'accommodation':bool(child.accommodation and child.accommodation_cleared)}, **details)
    db.add(movement)
    await db.flush()
    from ..services.junior_notification_policy import guardian_actions, guardian_channels
    if action not in guardian_actions(event):
        return movement
    # Missing contacts produce visible setup-required records for configured channels.
    contacts = list((await db.scalars(select(JuniorContact).where(
        JuniorContact.child_id == child.id, JuniorContact.notify.is_(True)))).all())
    config = await db.get(JuniorConfig,event.id)
    local = movement.occurred_at.replace(tzinfo=timezone.utc).astimezone(ZoneInfo(event.timezone or 'UTC'))
    labels = {'dropoff':'Drop-off recorded', 'classroom':'Arrived in classroom',
        'clear_allergy':'Allergy desk visit completed', 'clear_accommodation':'Accommodation desk visit completed',
        'clinic':'Departed for clinic', 'other':'Temporary departure recorded',
        'assign_wristband':'Screening wristband recorded', 'return':'Returned from '+('clinic' if movement.from_location=='clinic' else 'temporary departure')+' to Junior Platform', 'outing_depart':'Departed for outing',
        'outing_return':'Returned from outing', 'release':'Released to authorized adult',
        'intake':'Child record created', 'correction':'Child record updated', 'screening':'Screening recorded',
        'convention_checkin':'Checked into the convention (JP drop-off is separate)', 'contact':'Guardian details updated'}
    # Never copy medical notes, free-text movement reasons or phone numbers into messages.
    body = f'{event.name} / Festio Juniors: {child.name}. {labels.get(action, action)}. {local:%b %d, %I:%M %p %Z}.'
    if movement.programme_date!=local.date().isoformat():
        body=f'{event.name} / Festio Juniors: {child.name}. Prior programme day {movement.programme_date} reconciled: {labels.get(action, action)}. Recorded {local:%b %d, %I:%M %p %Z}.'
    if movement.session_id:
        from ..models import ExperienceStep
        session=await db.get(ExperienceStep,movement.session_id)
        if session and programme.metadata(session).get('kind')=='custody_session':body += f' Session: {session.title}.'
    if action == 'classroom':
        body += f' Classroom: {child.classroom}.'
    if action == 'release':
        body += f' Collected by {movement.adult_name} ({movement.relationship.replace("_", " ")}).'
    seen_recipients=set()
    for contact in contacts or [None]:
        for channel in guardian_channels(event):
            recipient = getattr(contact, 'email' if channel == 'email' else 'phone', None)
            if recipient and (channel,recipient.lower()) in seen_recipients:continue
            if recipient:seen_recipients.add((channel,recipient.lower()))
            error = None
            if not recipient:
                error = 'Guardian contact details missing'
            elif channel == 'sms' and not contact.sms_consent:
                error = 'Guardian SMS permission not recorded'
            message_body=body
            if channel=='sms' and guardian_channels(event)==('sms',) and action in ('dropoff','release','outing_depart','outing_return'):
                from ..services.junior_notification_policy import movement_sms
                message_body=movement_sms(child,movement,local)
            db.add(JuniorNotification(event_id=event.id,movement_id=movement.id,
                contact_id=contact.id if contact else None,channel=channel,recipient=recipient,
                body=message_body,status='setup_required' if error else ('queued' if config and config.notifications_enabled and not is_practice(event) else 'paused'),error=error))
    return movement


class ConfigIn(BaseModel):
    enabled: bool
    classrooms: list[str] = Field(default_factory=list, max_length=100)
    staff: dict[str, Role | Grant] = Field(default_factory=dict)
    notifications_enabled: bool = False
    photo_consent_enabled: bool | None = None
    photo_consent_wording: str | None = Field(default=None,min_length=30,max_length=2000)
    guardian_badges_enabled: bool | None = None
    guardian_sms_footer: bool | None = None
    guardian_channels: list[Literal['sms','email']] | None = Field(default=None,max_length=2)
    guardian_actions: list[Literal['dropoff','release','outing_depart','outing_return','classroom','clinic','other','return']] | None = Field(default=None,max_length=8)
    dropoff_start_date: date | None = None


@router.get('/config')
async def config_get(event_id: str, db=Depends(get_db), actor=Depends(require_event_member)):
    event = await db.get(Event,event_id)
    config = await db.get(JuniorConfig,event_id)
    try:
        _, _, role, admin = await access(event_id,actor,db,enabled=False,write=False)
    except HTTPException as exc:
        if exc.status_code != 403:
            raise
        role, admin = None, False
    membership=await db.scalar(select(EventUser).where(EventUser.event_id==event_id,EventUser.user_id==actor.id))
    readonly=bool(membership and membership.access_level=='view' and not actor.is_platform_superadmin and await _org_role(actor,event.org_id,db) not in ('owner','admin'))
    grant=(config.staff or {}).get(actor.id) if config else None
    readonly=readonly or bool(not admin and isinstance(grant,dict) and grant.get('read_only'))
    event_admin=actor.is_platform_superadmin or await _org_role(actor,event.org_id,db) in ('owner','admin') or bool(membership and membership.event_role=='manager' and not membership.guest_service_scoped)
    guest_access=event_admin or bool(membership and not membership.guest_service_scoped and (membership.can_view_guests or membership.can_manage_guests) and (membership.feature_permissions is None or membership.feature_permissions.get('guests') in ('view','manage')))
    from ..services.junior_notification_policy import guardian_channels, guardian_actions, guardian_sms_footer
    practice=None
    if admin and not is_practice(event):
        candidates=(await db.scalars(select(Event).where(Event.org_id==event.org_id,Event.is_test.is_(True),Event.junior_program_enabled.is_(True),Event.cancelled.is_(False)))).all()
        practice=next((e.id for e in candidates if is_practice(e) and e.setup_preferences.get('junior_practice_source')==event_id),None)
    return {'returning_dropoff_enabled':(event.setup_preferences or {}).get('junior_returning_dropoff_enabled') is True,'dropoff_classroom_receipt_enabled':(event.setup_preferences or {}).get('junior_dropoff_classroom_receipt_enabled') is True,'quick_checkin_enabled':(event.setup_preferences or {}).get('junior_quick_checkin_enabled') is True,'photo_consent_policy':photos.policy(event),'practice_mode':is_practice(event),'practice_event_id':practice,'practice_source_event_id':event.setup_preferences.get('junior_practice_source') if is_practice(event) else None,'enabled':bool(event.junior_program_enabled),'role':role,'simple_role':'admin' if admin else 'volunteer','permissions':sorted(role.permissions) if role else [],'can_reconcile':can(role,'reconcile'),'permission_catalog':permissions.CATALOG,'can_configure':admin and not readonly,'read_only':readonly,'can_open_guest_list':guest_access,
        'classroom_scope':'assigned' if db.info.get('junior_allowed_rooms') is not None else 'all','permission_schema':grant.get('schema',1) if isinstance(grant,dict) else 1,'can_export_reports':can(role,'export_reports'),'classrooms':[c for c in (config.classrooms or []) if c in db.info['junior_allowed_rooms']] if config and db.info.get('junior_allowed_rooms') is not None else config.classrooms if config else [],
        'support_rooms':[r for r in support_rooms(event) if db.info.get('junior_allowed_rooms') is None or r in db.info['junior_allowed_rooms']],'staff_rooms':[r for r in staff_rooms(event,config) if db.info.get('junior_allowed_rooms') is None or r in db.info['junior_allowed_rooms']],
        'staff':config.staff if config and admin else {},
        'notifications_enabled':bool(config and config.notifications_enabled),'guardian_sms_footer':guardian_sms_footer(event),'guardian_badges_enabled':bool((event.setup_preferences or {}).get('junior_guardian_badges_enabled',True)),'guardian_channels':guardian_channels(event),'guardian_actions':sorted(guardian_actions(event)),'today':days.day(event),
        'dropoff_start_date':config.dropoff_start_date if config else None,'programme_configured':bool(programme.settings(event).get('workflow_id')),'sessions_required':bool(programme.settings(event).get('sessions_required')),
        'available_staff':[{'id':u.id,'name':u.name,'view_only':eu.access_level=='view'} for eu,u in
            (await db.execute(select(EventUser,User).join(User,User.id==EventUser.user_id).where(EventUser.event_id==event_id))).all()] if admin else []}


class QuickCheckinIn(BaseModel):
    enabled: bool
    expected_enabled: bool


@router.put('/quick-checkin')
async def quick_checkin_put(event_id: str, body: QuickCheckinIn, db=Depends(get_db), actor=Depends(require_event_member)):
    event,_,_,admin = await access(event_id,actor,db,enabled=False)
    if not admin:
        raise HTTPException(403,'Only the event administrator can configure quick check-in')
    before=(event.setup_preferences or {}).get('junior_quick_checkin_enabled') is True
    if before!=body.expected_enabled:
        raise HTTPException(409,'Quick check-in availability changed elsewhere. Refresh before saving.')
    if before!=body.enabled:
        event.setup_preferences={**(event.setup_preferences or {}),'junior_quick_checkin_enabled':body.enabled}
        db.add(JuniorAudit(event_id=event_id,actor_id=actor.id,action='quick_checkin_setting_updated',detail={'before':before,'enabled':body.enabled}))
        await db.commit()
    return {'quick_checkin_enabled':body.enabled}


@router.put('/returning-dropoff')
async def returning_dropoff_put(event_id: str, body: QuickCheckinIn, db=Depends(get_db), actor=Depends(require_event_member)):
    event,_,_,admin=await access(event_id,actor,db,enabled=False)
    if not admin:raise HTTPException(403,'Only an administrator can configure returning drop-off')
    key='junior_returning_dropoff_enabled';before=(event.setup_preferences or {}).get(key) is True
    if before!=body.expected_enabled:raise HTTPException(409,'Returning drop-off changed elsewhere. Refresh before saving.')
    if before!=body.enabled:
        event.setup_preferences={**(event.setup_preferences or {}),key:body.enabled}
        db.add(JuniorAudit(event_id=event_id,actor_id=actor.id,action='returning_dropoff_setting_updated',detail={'before':before,'enabled':body.enabled}));await db.commit()
    return {'returning_dropoff_enabled':body.enabled}


@router.put('/dropoff-classroom-receipt')
async def dropoff_classroom_receipt_put(event_id: str, body: QuickCheckinIn, db=Depends(get_db), actor=Depends(require_event_member)):
    event,_,_,admin=await access(event_id,actor,db,enabled=False)
    if not admin:raise HTTPException(403,'Only the event administrator can configure drop-off classroom receipt')
    key='junior_dropoff_classroom_receipt_enabled'
    before=(event.setup_preferences or {}).get(key) is True
    if before!=body.expected_enabled:raise HTTPException(409,'Drop-off classroom receipt changed elsewhere. Refresh before saving.')
    if before!=body.enabled:
        event.setup_preferences={**(event.setup_preferences or {}),key:body.enabled}
        db.add(JuniorAudit(event_id=event_id,actor_id=actor.id,action='dropoff_classroom_receipt_setting_updated',detail={'before':before,'enabled':body.enabled}))
        await db.commit()
    return {'dropoff_classroom_receipt_enabled':body.enabled}


class ClassroomIn(BaseModel):
    classrooms: list[str] = Field(max_length=100)
    expected_classrooms: list[str] = Field(max_length=100)


class ClassroomRename(BaseModel):
    source: str = Field(min_length=1,max_length=100)
    target: str = Field(min_length=1,max_length=100)
    merge_empty: bool = False


class ClassroomRenamePreview(BaseModel):
    changes: list[ClassroomRename] = Field(min_length=1,max_length=100)


class ClassroomRenameApply(ClassroomRenamePreview):
    fingerprint: str = Field(min_length=64,max_length=64)
    request_id: str = Field(min_length=8,max_length=80)


@router.post('/classrooms/rename/preview')
async def classrooms_rename_preview(event_id: str, body: ClassroomRenamePreview, db=Depends(get_db), actor=Depends(require_event_member)):
    from ..services import junior_room_renames as renames
    event,config,_,admin=await access(event_id,actor,db,enabled=False)
    if not admin:raise HTTPException(403,'Only the event administrator can rename classrooms')
    report,_=await renames.plan(event,config,db,[c.model_dump() for c in body.changes])
    return report


@router.post('/classrooms/rename/apply')
async def classrooms_rename_apply(event_id: str, body: ClassroomRenameApply, db=Depends(get_db), actor=Depends(require_event_member)):
    from ..services import junior_room_renames as renames
    event,config,_,admin=await access(event_id,actor,db,enabled=False)
    if not admin:raise HTTPException(403,'Only the event administrator can rename classrooms')
    result=await renames.apply(event,config,db,actor,[c.model_dump() for c in body.changes],body.fingerprint,body.request_id)
    await db.commit()
    return result


class SupportRoomsIn(BaseModel):
    support_rooms: list[str] = Field(max_length=100)
    expected_support_rooms: list[str] = Field(max_length=100)


@router.put('/support-rooms')
async def support_rooms_put(event_id: str, body: SupportRoomsIn, db=Depends(get_db), actor=Depends(require_event_member)):
    event,config,_,admin = await access(event_id,actor,db,enabled=False)
    if not admin:raise HTTPException(403,'Only the event administrator can configure support rooms')
    event=await db.scalar(select(Event).where(Event.id==event_id).with_for_update().execution_options(populate_existing=True))
    config=await db.scalar(select(JuniorConfig).where(JuniorConfig.event_id==event_id).execution_options(populate_existing=True))
    before=support_rooms(event)
    if body.expected_support_rooms!=before:raise HTTPException(409,'Support rooms changed elsewhere. Reload before saving.')
    names=list(dict.fromkeys(name.strip() for name in body.support_rooms if name.strip()))
    if len({n.casefold() for n in names})!=len(names):raise HTTPException(400,'Each support room must have a unique name')
    if any(len(name)>100 for name in names):raise HTTPException(400,'Room names must be at most 100 characters')
    if {n.casefold() for n in names}&{n.casefold() for n in ((config.classrooms if config else []) or [])}:raise HTTPException(409,'A support room cannot also be a classroom')
    from ..junior_models import JuniorVolunteerProfile,JuniorVolunteerShift,JuniorInventory
    used=set(room for values in (await db.scalars(select(JuniorVolunteerProfile.classrooms).where(JuniorVolunteerProfile.event_id==event_id))).all() for room in (values or []))
    used.update((row.plan or {}).get('classroom') for row in (await db.scalars(select(JuniorVolunteerShift).where(JuniorVolunteerShift.event_id==event_id))).all())
    used.update((await db.scalars(select(JuniorInventory.storage_location).where(JuniorInventory.event_id==event_id))).all())
    if used & (set(before)-set(names)):raise HTTPException(409,'This room is used by volunteers, shifts or inventory. Update those references before removing it.')
    event.setup_preferences={**(event.setup_preferences or {}),'junior_support_rooms':names}
    db.add(JuniorAudit(event_id=event_id,actor_id=actor.id,action='support_rooms_updated',detail={'before':before,'support_rooms':names}))
    await db.commit()
    return {'support_rooms':names}


@router.put('/classrooms')
async def classrooms_put(event_id: str, body: ClassroomIn, db=Depends(get_db), actor=Depends(require_event_member)):
    event,config,_,admin = await access(event_id,actor,db,enabled=False)
    if not admin:
        raise HTTPException(403,'Only the event administrator can configure classrooms')
    await db.scalar(select(Event).where(Event.id==event_id).with_for_update().execution_options(populate_existing=True))
    config=await db.scalar(select(JuniorConfig).where(JuniorConfig.event_id==event_id).execution_options(populate_existing=True))
    before=list(config.classrooms or []) if config else []
    if body.expected_classrooms!=before:
        raise HTTPException(409,'Classrooms changed elsewhere. Reload saved classrooms, review your changes and save again.')
    classrooms=list(dict.fromkeys(x.strip() for x in body.classrooms if x.strip()))
    from ..services.junior_room_renames import validate_new_names
    validate_new_names(event,classrooms)
    if {x.casefold() for x in classrooms}&{x.casefold() for x in support_rooms(event)}:raise HTTPException(409,'Support rooms are not classrooms; configure them separately')
    if any(len(x)>100 for x in classrooms):
        raise HTTPException(400,'Classroom names must be at most 100 characters')
    existing=set((await db.scalars(select(JuniorChild.classroom).where(JuniorChild.event_id==event_id,JuniorChild.retired_at.is_(None),JuniorChild.classroom!=''))).all())
    from ..junior_models import JuniorVolunteerProfile,JuniorVolunteerShift
    profiles=(await db.scalars(select(JuniorVolunteerProfile).where(JuniorVolunteerProfile.event_id==event_id))).all()
    shifts=(await db.scalars(select(JuniorVolunteerShift).where(JuniorVolunteerShift.event_id==event_id,JuniorVolunteerShift.enabled.is_(True),JuniorVolunteerShift.checked_out_at.is_(None)))).all()
    from ..models import EventTeamGroup,EventTeamGroupMember
    groups=(await db.scalars(select(EventTeamGroup).where(EventTeamGroup.event_id==event_id,EventTeamGroup.domain=='junior',EventTeamGroup.kind=='classroom',EventTeamGroup.archived.is_(False)))).all()
    existing.update(c for group in groups for c in (group.definition or {}).get('classrooms',[]))
    memberships=(await db.scalars(select(EventTeamGroupMember).where(EventTeamGroupMember.event_id==event_id,EventTeamGroupMember.domain=='junior',EventTeamGroupMember.kind=='classroom'))).all()
    existing.update(c for member in memberships for c in (member.baseline or {}).get('classrooms',[]))
    existing.update(c for profile in profiles for c in (profile.classrooms or []))
    existing.update(shift.plan['classroom'] for shift in shifts if shift.plan.get('classroom'))
    if existing & (set(before)-set(classrooms)):
        raise HTTPException(409,'This classroom is in use. Use Rename classroom below to update its linked assignments together.')
    if not config:config=JuniorConfig(event_id=event_id);db.add(config)
    config.classrooms=classrooms
    programme.sync_classroom_groups(event,classrooms,db,actor)
    db.add(JuniorAudit(event_id=event_id,actor_id=actor.id,action='classrooms_updated',detail={'before':before,'classrooms':classrooms}))
    await db.commit()
    return {'classrooms':classrooms}


@router.put('/config')
async def config_put(event_id: str, body: ConfigIn, db=Depends(get_db), actor=Depends(require_event_member)):
    event,config,_,admin = await access(event_id,actor,db,enabled=False)
    if not admin:
        raise HTTPException(403,'Only the event administrator can configure this module')
    await db.scalar(select(Event).where(Event.id==event_id).with_for_update().execution_options(populate_existing=True))
    config=await db.scalar(select(JuniorConfig).where(JuniorConfig.event_id==event_id).execution_options(populate_existing=True))
    if not body.enabled:
        await safety.require_safe_disable(db, event)
    if body.dropoff_start_date and not (days.day(event,event.event_date)<=body.dropoff_start_date.isoformat()<=days.day(event,event.event_end_date or event.event_date)):
        raise HTTPException(400,'Drop-off start date must be within the event dates')
    staff=body.model_dump(mode='json')['staff'] if 'staff' in body.model_fields_set else (config.staff or {}) if config else {}
    if config and 'staff' in body.model_fields_set and any(isinstance(v,dict) and not isinstance(staff.get(k),dict) for k,v in (config.staff or {}).items()):raise HTTPException(409,'Refresh the app and manage Admin/Volunteer permissions in Volunteers')
    if config and 'staff' in body.model_fields_set:
        from ..models import EventTeamGroupMember
        grouped=(await db.scalars(select(EventTeamGroupMember).where(EventTeamGroupMember.event_id==event_id,EventTeamGroupMember.domain=='junior',EventTeamGroupMember.kind=='access'))).all()
        for member in grouped:
            eu=await db.get(EventUser,member.event_user_id)
            if eu and staff.get(eu.user_id)!=(config.staff or {}).get(eu.user_id):raise HTTPException(409,'Edit inherited access through Groups & assignments in Team')
    assigned = set((await db.scalars(select(EventUser.user_id).where(EventUser.event_id == event_id))).all())
    if not set(body.staff).issubset(assigned):
        raise HTTPException(400,'Junior staff must already be assigned to this event')
    classrooms = list(dict.fromkeys(x.strip() for x in (body.classrooms if 'classrooms' in body.model_fields_set else (config.classrooms if config else [])) if x.strip()))
    from ..services.junior_room_renames import validate_new_names
    validate_new_names(event,classrooms)
    if {x.casefold() for x in classrooms}&{x.casefold() for x in support_rooms(event)}:raise HTTPException(409,'Support rooms are not classrooms; configure them separately')
    if any(len(x)>100 for x in classrooms):
        raise HTTPException(400,'Classroom names must be at most 100 characters')
    existing = set((await db.scalars(select(JuniorChild.classroom).where(JuniorChild.event_id==event_id,JuniorChild.retired_at.is_(None),JuniorChild.classroom!=''))).all())
    from ..models import EventTeamGroup,EventTeamGroupMember
    group_definitions=(await db.scalars(select(EventTeamGroup).where(EventTeamGroup.event_id==event_id,EventTeamGroup.domain=='junior',EventTeamGroup.kind=='classroom',EventTeamGroup.archived.is_(False)))).all()
    existing.update(c for group in group_definitions for c in (group.definition or {}).get('classrooms',[]))
    group_members=(await db.scalars(select(EventTeamGroupMember).where(EventTeamGroupMember.event_id==event_id,EventTeamGroupMember.domain=='junior',EventTeamGroupMember.kind=='classroom'))).all()
    existing.update(c for member in group_members for c in (member.baseline or {}).get('classrooms',[]))
    if not existing.issubset(set(classrooms)):
        raise HTTPException(409,'Reassign children before removing their classroom')
    if body.photo_consent_enabled is not None:
        event.setup_preferences={**(event.setup_preferences or {}),'junior_photo_consent_enabled':body.photo_consent_enabled}
    if body.photo_consent_wording is not None:
        if len(body.photo_consent_wording.strip())<30:raise HTTPException(422,'Explain how photos will be used')
        event.setup_preferences={**(event.setup_preferences or {}),'junior_photo_consent_wording':body.photo_consent_wording.strip()}
    if body.guardian_sms_footer is not None:
        event.setup_preferences={**(event.setup_preferences or {}),'junior_guardian_sms_footer':body.guardian_sms_footer}
    if body.guardian_badges_enabled is not None:
        event.setup_preferences={**(event.setup_preferences or {}),'junior_guardian_badges_enabled':body.guardian_badges_enabled}
    if body.guardian_channels is not None or body.guardian_actions is not None:
        policy=dict((event.setup_preferences or {}).get('junior_guardian_delivery') or {})
        if body.guardian_channels is not None:policy['channels']=list(dict.fromkeys(body.guardian_channels))
        if body.guardian_actions is not None:policy['actions']=list(dict.fromkeys(body.guardian_actions))
        event.setup_preferences={**(event.setup_preferences or {}),'junior_guardian_delivery':policy}
    if body.notifications_enabled and is_practice(event):raise HTTPException(409,'Guardian sending is disabled in practice events')
    if body.notifications_enabled:
        await shared.roster(event,db)
        from ..config import settings
        from services import messaging
        from ..services.junior_notification_policy import guardian_channels
        channels=guardian_channels(event)
        if not channels:raise HTTPException(409,'Choose a guardian delivery channel first')
        if set(channels) & set(event.blocked_messaging_channels or []):
            raise HTTPException(409,'A required guardian channel is blocked by the platform')
        if 'email' in channels and not (settings.resend_api_key or settings.smtp_host or (settings.bird_email_api_base and settings.bird_access_key and settings.bird_workspace_id)):
            raise HTTPException(409,'Verify the email provider before enabling guardian sending')
        contacts=(await db.scalars(select(JuniorContact).join(JuniorChild,JuniorChild.id==JuniorContact.child_id).where(
            JuniorChild.event_id==event_id,JuniorContact.notify.is_(True)))).all()
        if channels==('sms',):
            if not any(c.phone and c.sms_consent and messaging._channel_ready('sms',c.phone) for c in contacts):
                raise HTTPException(409,'At least one guardian needs a mobile number and recorded SMS permission')
        elif not contacts or any(not c.email or not c.phone or not c.sms_consent for c in contacts):
            raise HTTPException(409,'Complete email, mobile and SMS permission for every designated guardian first')
        if channels!=('sms',) and 'sms' in channels and not all(messaging._channel_ready('sms',c.phone) for c in contacts):
            raise HTTPException(409,'Verify SMS provider readiness before enabling guardian sending')
    if not config:
        config=JuniorConfig(event_id=event_id)
        db.add(config)
    db.add(JuniorAudit(event_id=event_id,actor_id=actor.id,action='settings_updated',detail={
        'enabled':body.enabled,'classrooms':classrooms,'staff':staff,'notifications_enabled':body.notifications_enabled,'guardian_delivery':(event.setup_preferences or {}).get('junior_guardian_delivery')}))
    event.junior_program_enabled=body.enabled
    config.classrooms=classrooms
    programme.sync_classroom_groups(event,classrooms,db,actor)
    config.staff=staff
    config.notifications_enabled=body.notifications_enabled
    if 'dropoff_start_date' in body.model_fields_set:
        config.dropoff_start_date=body.dropoff_start_date.isoformat() if body.dropoff_start_date else None
        db.add(JuniorAudit(event_id=event_id,actor_id=actor.id,action='dropoff_schedule_updated',detail={'dropoff_start_date':config.dropoff_start_date}))
    await db.commit()
    return await config_get(event_id,db,actor)


class ContactIn(BaseModel):
    guardian_guest_id: str | None = None
    guardian_updated_at: datetime | None = None
    name: str = Field(min_length=1,max_length=255)
    relationship: str = Field(min_length=1,max_length=30)
    email: EmailStr | None = None
    phone: str | None = Field(default=None,pattern=r'^\+[1-9]\d{7,14}$')
    sms_consent: bool = False
    adult_verified: bool = False
    pickup_authorized: bool = False
    notify: bool = True

    @field_validator('relationship')
    @classmethod
    def relationship_not_blank(cls,value):
        if not value.strip():raise ValueError('Relationship is required')
        return value.strip()

    @field_validator('name')
    @classmethod
    def name_not_blank(cls,value):
        if not value.strip(): raise ValueError('Name is required')
        return value.strip()


class ChildIn(BaseModel):
    guest_id: str | None = None
    confirm_junior: bool = False
    name: str = Field(min_length=1,max_length=255)
    reference: str | None = Field(default=None,max_length=100)
    age_group: str = Field(default='Pending confirmation',max_length=80)
    classroom: str = Field(default='',max_length=100)
    guardian: ContactIn | None = None
    confirm_same_name: bool = False

    @field_validator('name')
    @classmethod
    def not_blank(cls,value):
        if not value.strip(): raise ValueError('This field is required')
        return value.strip()

    @field_validator('age_group','classroom')
    @classmethod
    def optional_text(cls,value):
        return value.strip()


async def create_child(event,config,body,actor,db,*,rows=None):
    if body.classroom and body.classroom not in (config.classrooms or []):
        raise HTTPException(400,'Choose a configured classroom')
    if rows is None:rows=await shared.roster(event,db)
    ref=(body.reference or '').strip() or None
    if ref and any(c.reference==ref for c in rows):
        raise HTTPException(409,'This roster reference already exists')
    if not body.confirm_same_name and any(c.name.casefold()==body.name.casefold() for c in rows):
        raise HTTPException(409,'A child with this name exists. Review the roster before confirming a different child.')
    if body.guest_id and any(c.guest_id==body.guest_id for c in rows):
        raise HTTPException(409,'This junior is already in Junior Platform. Open their existing record.')
    if body.guest_id and await db.scalar(select(JuniorChild.id).where(JuniorChild.guest_id==body.guest_id,JuniorChild.retired_at.is_not(None))):
        raise HTTPException(409,'This is a retained historical child record. Add a fresh identity for a different child.')
    guest=await shared.resolve_person(event,db,guest_id=body.guest_id,name=body.name,junior=True,
        confirm_same_name=body.confirm_same_name,confirm_junior=body.confirm_junior)
    child=JuniorChild(id=guest.id,guest_id=guest.id,event_id=event.id,name=shared.person_name(guest),reference=ref,age_group=body.age_group.strip() or 'Pending confirmation',classroom=body.classroom.strip())
    db.add(child)
    await db.flush()
    if body.guardian:
        await add_contact(event,child,body.guardian,actor,db)
        await db.flush()
    await audit(db,event,child,actor,'intake',request_id='intake:'+child.id)
    await shared.refresh_child(event,child,db)
    return child


async def add_contact(event,child,body,actor,db):
    if body.pickup_authorized and not body.adult_verified:
        raise HTTPException(400,'Verify adulthood before authorizing pickup')
    guardian=None
    if not body.guardian_guest_id:
        matches=[g for g in (await db.scalars(select(Guest).where(Guest.event_id==event.id))).all() if shared.person_name(g).casefold()==body.name.casefold()]
        if len(matches)>1:raise HTTPException(409,'Multiple guests share this name. Select the correct guardian from Guest List.')
        if matches:
            guardian=matches[0]
            if (body.email and str(body.email)!=guardian.email) or (body.phone and body.phone!=guardian.phone):
                raise HTTPException(409,'Guardian exists in Guest List with different contact details. Select and review that record first.')
    guardian=guardian or await shared.resolve_person(event,db,guest_id=body.guardian_guest_id,name=body.name,
        email=str(body.email) if body.email else None,phone=body.phone,sms_consent=body.sms_consent)
    if guardian.id==child.guest_id or shared.is_junior(event,guardian):raise HTTPException(400,'Choose an adult guardian, not a junior')
    if await db.scalar(select(JuniorContact.id).where(JuniorContact.child_id==child.id,JuniorContact.guardian_guest_id==guardian.id)):
        raise HTTPException(409,'This guardian is already linked. Edit the existing contact.')
    shared.set_authorization(event,child,guardian.id,body.relationship,body.pickup_authorized)
    row=JuniorContact(child_id=child.id,guardian_guest_id=guardian.id,verified_by=actor.id,
        name=shared.person_name(guardian),email=guardian.email,phone=guardian.phone,sms_consent=bool(guardian.sms_consent),
        relationship=body.relationship,adult_verified=body.adult_verified,pickup_authorized=body.pickup_authorized,notify=body.notify)
    db.add(row)
    return row


@router.post('/children',status_code=201)
async def child_add(event_id: str, body: ChildIn, db=Depends(get_db), actor=Depends(require_event_member)):
    event,config,role,_=await access(event_id,actor,db,roles=['intake','supervisor'])
    # Serialize roster additions per event for deterministic duplicate detection.
    await db.scalar(select(Event).where(Event.id==event_id).with_for_update())
    child=await create_child(event,config,body,actor,db)
    await db.commit()
    return output_child(child,role)


class ImportIn(BaseModel):
    children: list[ChildIn] = Field(min_length=1,max_length=200)


@router.get('/guests')
async def guest_candidates(event_id: str, db=Depends(get_db), actor=Depends(require_event_member)):
    event,_,_,_=await access(event_id,actor,db,roles=['intake','supervisor'],write=False)
    rows=(await db.scalars(select(Guest).where(Guest.event_id==event_id).order_by(Guest.first_name,Guest.last_name))).all()
    enrolled=set((await db.scalars(select(JuniorChild.guest_id).where(JuniorChild.event_id==event_id))).all())
    return [{'id':g.id,'name':shared.person_name(g),'email':g.email,'phone':g.phone,'sms_consent':bool(g.sms_consent),
        'is_junior':shared.is_junior(event,g),'enrolled':g.id in enrolled or shared.is_junior(event,g)} for g in rows]


class ResolveIn(BaseModel):
    token: str = Field(min_length=1,max_length=1000)


@router.post('/resolve')
async def resolve_badge(event_id: str, body: ResolveIn, db=Depends(get_db), actor=Depends(require_event_member)):
    from urllib.parse import urlsplit
    from sqlalchemy import or_
    event,_,_,_=await access(event_id,actor,db,roles=['scanner','intake','support','supervisor'],write=False)
    token=body.token.strip()
    if token.startswith('festio-jp:'):
        child=await child_for(event_id,token[len('festio-jp:'):],db)
    else:
        plain_id='://' not in token
        if not plain_id:token=urlsplit(token).path.rstrip('/').split('/')[-1]
        guest=await db.scalar(select(Guest).where(Guest.event_id==event_id,or_(Guest.qr_token==token,Guest.invite_token==token)))
        if guest:
            if db.info.get('junior_allowed_rooms') is not None:
                linked=await db.scalar(select(JuniorChild).where(JuniorChild.event_id==event_id,JuniorChild.guest_id==guest.id))
                if not linked or not scope_visible(linked,db):raise HTTPException(404,'Child not found in your assigned classrooms')
            if not shared.is_junior(event,guest):raise HTTPException(409,'This guest is not marked as a junior. Ask intake to review their Guest List record.')
            await shared.roster(event,db)
            child=await db.scalar(select(JuniorChild).where(JuniorChild.event_id==event_id,JuniorChild.guest_id==guest.id))
        else:
            # Printed participant IDs identify an existing child; they are not
            # admission or pickup credentials. Never create or fuzzy-match a child.
            from sqlalchemy import func
            matches=(await db.scalars(select(JuniorChild).where(
                JuniorChild.event_id==event_id,JuniorChild.retired_at.is_(None),
                func.lower(func.trim(JuniorChild.reference))==token.lower()
            ).limit(2))).all() if plain_id and token else []
            if not matches:raise HTTPException(404,'Badge or participant ID not found in this event’s Junior Platform roster')
            if len(matches)!=1:raise HTTPException(409,'Participant ID matches more than one child. Ask intake to resolve the duplicate ID.')
            child=matches[0]
            if not scope_visible(child,db):raise HTTPException(404,'Child not found in your assigned classrooms')
            guest=await db.get(Guest,child.guest_id) if child.guest_id else None
            if not guest or guest.event_id!=event_id or not shared.is_junior(event,guest):
                raise HTTPException(409,'This participant ID is no longer linked to an active junior. Ask intake to review the record.')
    if child and not scope_visible(child,db):raise HTTPException(404,'Child not found in your assigned classrooms')
    if not child or child.retired_at:raise HTTPException(409,'This badge belongs to a retained historical child record. Ask an administrator to review the current child.')
    await db.commit()
    return {'child_id':child.id,'guest_id':child.guest_id}


@router.post('/import',status_code=201)
async def roster_import(event_id: str, body: ImportIn, db=Depends(get_db), actor=Depends(require_event_member)):
    event,config,role,_=await access(event_id,actor,db,roles=['intake','supervisor'])
    await db.scalar(select(Event).where(Event.id==event_id).with_for_update())
    result=[]
    existing=await shared.roster(event,db)
    for row in body.children:
        created=await create_child(event,config,row,actor,db,rows=existing)
        existing.append(created)
        result.append(output_child(created,role))
    await db.commit()
    return result


def family_links(event, children, contacts):
    """Group by the saved guardian ID, never a shared surname or phone."""
    by_child={child.id:child for child in children}
    groups={}
    for contact in contacts:
        child=by_child.get(contact.child_id)
        if not child or not contact.guardian_guest_id:continue
        group=groups.setdefault(contact.guardian_guest_id,{'name':contact.name,'phone':contact.phone or '', 'email':contact.email or '', 'children':{}})
        group['children'][child.id]=(child,contact)
    return groups


async def family_context(event_id,actor,db):
    event,config,role,_=await access(event_id,actor,db,write=False,permission='checkin')
    rows=await shared.roster(event,db)
    contacts=(await db.scalars(select(JuniorContact).join(JuniorChild,JuniorChild.id==JuniorContact.child_id).where(JuniorChild.event_id==event_id))).all()
    guardians=(await db.scalars(select(Guest).where(Guest.event_id==event_id))).all()
    valid_ids={guest.id for guest in guardians if not shared.is_junior(event,guest)}
    return event,config,role,family_links(event,rows,[contact for contact in contacts if contact.guardian_guest_id in valid_ids])


@router.get('/families')
async def family_search(event_id:str,q:str=Query(min_length=2,max_length=120),db=Depends(get_db),actor=Depends(require_event_member)):
    event,_,_,groups=await family_context(event_id,actor,db)
    import re
    term=q.strip().casefold();digits=re.sub(r'\D','',term)
    if len(term)<2:raise HTTPException(400,'Enter at least two characters')
    results=[]
    for gid,group in groups.items():
        if term not in (group['name']+' '+group['email']).casefold() and not (len(digits)>=4 and digits in re.sub(r'\D','',group['phone'])):continue
        phone=group['phone'];email=group['email']
        results.append({'id':gid,'name':group['name'],'phone_hint':'••• '+phone[-4:] if phone else '', 'email_hint':email[:1]+'•••@'+email.split('@')[-1] if '@' in email else '', 'child_count':len(group['children'])})
    await db.commit()
    return {'guardians':sorted(results,key=lambda row:row['name'].casefold())[:20]}


@router.get('/families/{guardian_id}')
async def family_detail(event_id:str,guardian_id:str,db=Depends(get_db),actor=Depends(require_event_member)):
    event,cfg,role,groups=await family_context(event_id,actor,db)
    group=groups.get(guardian_id)
    if not group:raise HTTPException(404,'No currently linked children found for this guardian')
    from ..services import junior_screening
    children=[]
    photo_records=await photos.records(db,event_id)
    for child,contact in group['children'].values():
        child._photo_consent=photo_records.get(child.id)
        row=output_child(child,role)
        row['family_contact']={'id':contact.id,'name':contact.name,'relationship':contact.relationship,'adult_verified':bool(contact.adult_verified),'guardian_guest_id':contact.guardian_guest_id}
        row['screening_profile']=await junior_screening.profile(event,child,db,restricted=can(role,'support'))
        from ..services.junior_returning import plan as returning_plan
        row['returning_dropoff']=await returning_plan(event,child,cfg,role,db,profile=row['screening_profile'])
        children.append(row)
    await db.commit()
    return {'guardian':{'id':guardian_id,'name':group['name'],'phone_hint':'••• '+group['phone'][-4:] if group['phone'] else ''},'children':sorted(children,key=lambda row:row['name'].casefold())}


@router.get('/children')
async def children(event_id: str, db=Depends(get_db), actor=Depends(require_event_member), guardian_phone: str|None=Query(default=None,max_length=80)):
    event,_,role,_=await access(event_id,actor,db,write=False)
    if not can(role,'view_children'):raise HTTPException(403,'Permission to view children is required')
    wanted=None
    if guardian_phone is not None:
        import re
        if not any(can(role,p) for p in ('checkin','children','messages')):raise HTTPException(403,'Guardian phone lookup requires handoff or guardian-contact access')
        if not re.fullmatch(r'[+\d\s().-]+',guardian_phone):raise HTTPException(422,'Enter a phone number')
        wanted=re.sub(r'\D','',guardian_phone)
        if wanted.startswith('00'):wanted=wanted[2:]
        if len(wanted)<3:raise HTTPException(422,'Enter at least three phone digits')
    if wanted is None:
        rows=await shared.roster(event,db)
    else:
        # A typed lookup must not synchronize every child and guardian on each keypress.
        statement=select(JuniorChild).where(JuniorChild.event_id==event_id,JuniorChild.retired_at.is_(None))
        if db.info.get('junior_allowed_rooms') is not None:statement=statement.where(JuniorChild.classroom.in_(db.info['junior_allowed_rooms']))
        rows=list((await db.scalars(statement)).all())
        contacts=(await db.execute(select(JuniorContact.child_id,JuniorContact.phone).where(JuniorContact.child_id.in_([c.id for c in rows])))).all() if rows else []
        matching={child_id for child_id,phone in contacts if phone and wanted in re.sub(r'\D','',phone)}
        rows=[c for c in rows if c.id in matching and await shared.refresh_child(event,c,db)]
    from ..services.junior_outing_source import child_qualifications
    qualifications=await child_qualifications(event,db)
    photo_records=await photos.records(db,event_id)
    for child in rows:child._photo_consent=photo_records.get(child.id)
    await db.commit()
    return [{**output_child(c,role),**({'outing_qualification':qualifications[c.id]} if c.id in qualifications else {})} for c in rows]


async def movement_history_rows(event_id, role, db, history, session_id=None):
    entries=[{k:getattr(m,k) for k in ('id','action','from_location','to_location','adult_name','relationship','actor_id','occurred_at','wristbands','programme_date','session_id')} for m in history]
    from ..models import ExperienceStep,ExperienceWorkflow
    session_ids={m.session_id for m in history if m.session_id}|({session_id} if session_id else set())
    titles=dict((await db.execute(select(ExperienceStep.id,ExperienceStep.title).join(ExperienceWorkflow).where(ExperienceStep.id.in_(session_ids),ExperienceWorkflow.event_id==event_id))).all()) if session_ids else {}
    for entry in entries:entry['session_name']=titles.get(entry.get('session_id'))
    actor_ids={m.actor_id for m in history}
    names={u.id:u.name for u in (await db.scalars(select(User).where(User.id.in_(actor_ids)))).all()}
    for entry,m in zip(entries,history):
        entry['actor_name']=names.get(m.actor_id,'Former volunteer')
        if can(role,'children') and m.action=='correction':
            entry['correction'],source=correction_details(m.notes)
            if source:entry['record_source']=source
    return entries, titles.get(session_id)


@router.get('/children/{child_id}')
async def child_detail(event_id: str, child_id: str, db=Depends(get_db), actor=Depends(require_event_member)):
    event,_,role,_=await access(event_id,actor,db,write=False)
    if not can(role,'view_children'):raise HTTPException(403,'Permission to view children is required')
    child=await child_for(event_id,child_id,db)
    result=output_child(child,role)
    from ..services.junior_outing_source import child_qualifications
    qualification=(await child_qualifications(event,db)).get(child.id)
    if qualification:result['outing_qualification']=qualification
    from ..services.junior_screening import profile as screening_profile
    result['screening_profile']=await screening_profile(await db.get(Event,event_id),child,db,restricted=can(role,'support'))
    from ..services.junior_returning import plan as returning_plan
    result['returning_dropoff']=await returning_plan(event,child,await db.get(JuniorConfig,event_id),role,db,profile=result['screening_profile'])
    import base64, io, qrcode
    image=io.BytesIO()
    guest=await db.get(Guest,child.guest_id)
    qrcode.make(guest.qr_token).save(image,format='PNG')
    result['badge_data_url']='data:image/png;base64,'+base64.b64encode(image.getvalue()).decode()
    contacts=(await db.scalars(select(JuniorContact).where(JuniorContact.child_id==child_id))).all()
    result['photo_consent']=photos.snapshot(getattr(child,'_photo_consent',None),detail=can(role,'checkin') or can(role,'children'))
    result['contacts']=[{k:getattr(c,k) for k in
        (('id','guardian_guest_id','name','relationship','adult_verified','pickup_authorized','email','phone','sms_consent','notify')
         if can(role,'children') or can(role,'messages') else ('id','guardian_guest_id','name','relationship','adult_verified','pickup_authorized'))} for c in contacts]
    if can(role,'children'):
        for entry,contact in zip(result['contacts'],contacts):
            guardian=await db.get(Guest,contact.guardian_guest_id) if contact.guardian_guest_id else None
            entry['guardian_updated_at']=guardian.updated_at if guardian else None
    history,next_cursor=await history_page(db,JuniorMovement,
        [JuniorMovement.event_id==event_id,JuniorMovement.child_id==child_id],JuniorMovement.occurred_at)
    result['history'],result['session_name']=await movement_history_rows(event_id,role,db,history,child.session_id)
    result['history_next_cursor']=next_cursor
    await db.commit()
    return result


class PhotoConsentIn(BaseModel):
    version: int
    request_id: str = Field(min_length=8,max_length=80)
    choice: Literal['yes','no','declined','internal','public']
    contact_id: str | None = Field(default=None,min_length=1,max_length=36)
    guardian_confirmed: bool | None = None
    guardian_authority_confirmed: bool | None = None
    policy_revision: str = Field(min_length=64,max_length=64)


@router.put('/children/{child_id}/photo-consent')
async def photo_consent_save(event_id:str,child_id:str,body:PhotoConsentIn,db=Depends(get_db),actor=Depends(require_event_member)):
    event,_,role,_=await access(event_id,actor,db)
    if not (can(role,'checkin') or can(role,'children')):raise HTTPException(403,'Check-in or child-edit permission is required')
    child=await child_for(event_id,child_id,db,True)
    if body.contact_id is None:
        contacts=(await db.scalars(select(JuniorContact).where(JuniorContact.child_id==child.id))).all()
        if body.choice in ('yes','no'):
            # Record the answer against the existing registered contact. An imported
            # emergency-contact label neither grants nor removes pickup authority.
            linked=next((c for c in contacts if c.guardian_guest_id),None)
        else:
            links=(event.guardian_authorizations or {}).get(child.guest_id) or []
            linked=next((c for link in links for c in contacts if c.guardian_guest_id==link.get('guardian_guest_id') and c.relationship.strip().casefold() in ('parent','guardian','legal_guardian','legal guardian')),None)
        if not linked:raise HTTPException(422,'This child needs a linked guardian contact')
        body=body.model_copy(update={'contact_id':linked.id})
    # A Yes/No click is the staff recording of the linked guardian's answer.
    # Older three-choice clients retain their explicit confirmation checks.
    confirmed=(body.guardian_confirmed is not False and body.guardian_authority_confirmed is not False) if body.choice in ('yes','no') else (body.guardian_confirmed is True and body.guardian_authority_confirmed is True)
    # Event/child locks serialize edits and retries; a retry never overwrites a later choice.
    previous=(await db.scalars(select(JuniorAudit).where(JuniorAudit.event_id==event_id,JuniorAudit.action=='photo_consent'))).all()
    prior=next((r for r in previous if (r.detail or {}).get('request_id')==body.request_id),None)
    signature={'child_id':child.id,'choice':body.choice,'contact_id':body.contact_id,'policy_revision':body.policy_revision}
    if prior:
        if any((prior.detail or {}).get(k)!=v for k,v in signature.items()) or not confirmed:raise HTTPException(409,'This request was used for a different consent choice')
        return {'photo_consent':photos.snapshot(getattr(child,'_photo_consent',None),True),'version':child.version}
    p=photos.policy(event)
    # Withdrawal remains available even when new consent collection is switched off.
    if not p['enabled'] and body.choice not in ('declined','no'):raise HTTPException(409,'Photo permission collection is paused. Existing restrictions still apply.')
    if p['revision']!=body.policy_revision:raise HTTPException(409,'Permission wording changed. Refresh and review it with the guardian.')
    check_version(child,body.version)
    if not confirmed:raise HTTPException(422,'Confirm the parent or legal guardian made this choice')
    contact=await db.get(JuniorContact,body.contact_id)
    if not contact or contact.child_id!=child.id or not contact.guardian_guest_id:raise HTTPException(422,'Choose a currently linked guardian')
    link=next((entry for entry in ((event.guardian_authorizations or {}).get(child.guest_id) or []) if entry.get('guardian_guest_id')==contact.guardian_guest_id),None)
    guardian=await shared.refresh_contact(event,child,contact,db)
    if not guardian:raise HTTPException(422,'Verify the existing guardian contact link in Guest List')
    if body.choice not in ('yes','no'):
        if not link or contact.relationship.strip().casefold() not in ('parent','guardian','legal_guardian','legal guardian'):raise HTTPException(422,'A parent or legal guardian must make this choice; pickup authorization is not photo consent')
    row=JuniorAudit(event_id=event_id,actor_id=actor.id,action='photo_consent',detail={**signature,'request_id':body.request_id,'guardian_name':contact.name,'wording':p['wording'],'previous_choice':photos.snapshot(getattr(child,'_photo_consent',None))['choice'],'guardian_confirmed':True,'guardian_authority_confirmed':body.guardian_authority_confirmed is True,'contact_relationship':contact.relationship,'registered_contact_inherited':body.choice in ('yes','no')})
    db.add(row);tick(child);await db.flush();await db.commit()
    return {'photo_consent':photos.snapshot(row,True),'version':child.version}


@router.get('/children/{child_id}/history')
async def child_history(event_id: str, child_id: str, before_id: str | None = None,
                        limit: int = Query(100,ge=1,le=300), db=Depends(get_db), actor=Depends(require_event_member)):
    _,_,role,_=await access(event_id,actor,db,permission='view_children',write=False)
    await child_for(event_id,child_id,db)
    rows,cursor=await history_page(db,JuniorMovement,
        [JuniorMovement.event_id==event_id,JuniorMovement.child_id==child_id],JuniorMovement.occurred_at,
        before_id=before_id,limit=limit)
    items,_=await movement_history_rows(event_id,role,db,rows)
    await db.commit()
    return {'items':items,'next_cursor':cursor}


class CorrectionIn(BaseModel):
    version: int
    name: str = Field(min_length=1,max_length=255)
    classroom: str = Field(default='',max_length=100)
    age_group: str | None = Field(default=None,min_length=1,max_length=80)
    reason: str = Field(min_length=3,max_length=1000)


@router.patch('/children/{child_id}')
async def child_correct(event_id: str, child_id: str, body: CorrectionIn, db=Depends(get_db), actor=Depends(require_event_member)):
    event,config,role,_=await access(event_id,actor,db,roles=['intake','supervisor'])
    child=await child_for(event_id,child_id,db,True)
    check_version(child,body.version)
    if not body.name.strip() or (body.classroom and body.classroom not in config.classrooms):
        raise HTTPException(400,'Provide a name and configured classroom')
    if child.location=='classroom' and not body.classroom:
        raise HTTPException(409,'Record departure before clearing an occupied classroom assignment')
    old={'name':child.name,'classroom':child.classroom,'age_group':child.age_group}
    child.name=body.name.strip()
    guest=await db.get(Guest,child.guest_id)
    guest.first_name,guest.last_name=shared.split_name(body.name)
    child.classroom=body.classroom
    if body.age_group is not None:child.age_group=body.age_group.strip() or child.age_group
    tick(child)
    import json
    await audit(db,event,child,actor,'correction',request_id='correction:'+child.id+':'+str(child.version),
        notes=json.dumps({'before':old,'after':{'name':child.name,'classroom':child.classroom,'age_group':child.age_group},'reason':body.reason}))
    await db.commit()
    return output_child(child,role)


@router.post('/children/{child_id}/contacts',status_code=201)
async def contact_add(event_id: str, child_id: str, body: ContactIn, db=Depends(get_db), actor=Depends(require_event_member)):
    event,_,_,_=await access(event_id,actor,db,roles=['intake','supervisor'])
    child=await child_for(event_id,child_id,db,True)
    existing=(await db.scalars(select(JuniorContact).where(JuniorContact.child_id==child.id))).all()
    if any(c.name.casefold()==body.name.casefold() and c.relationship==body.relationship for c in existing):
        raise HTTPException(409,'This contact exists. Edit their details or authorization instead.')
    contact=await add_contact(event,child,body,actor,db)
    await db.flush()
    tick(child)
    await audit(db,event,child,actor,'contact',request_id='contact:'+contact.id)
    await db.commit()
    return {'id':contact.id}


class ContactUpdateIn(ContactIn):
    version: int


@router.put('/children/{child_id}/contacts/{contact_id}')
async def contact_update(event_id: str, child_id: str, contact_id: str, body: ContactUpdateIn, db=Depends(get_db), actor=Depends(require_event_member)):
    event,_,_,_=await access(event_id,actor,db,roles=['intake','supervisor'])
    child=await child_for(event_id,child_id,db,True)
    check_version(child,body.version)
    contact=await db.scalar(select(JuniorContact).where(JuniorContact.id==contact_id,JuniorContact.child_id==child.id))
    if not contact:raise HTTPException(404,'Contact not found')
    if body.pickup_authorized and not body.adult_verified:raise HTTPException(400,'Verify adulthood before authorizing pickup')
    guardian=await db.get(Guest,contact.guardian_guest_id) if contact.guardian_guest_id else None
    if not guardian or guardian.event_id!=event_id:raise HTTPException(409,'Guardian is no longer in Guest List')
    if body.guardian_updated_at and guardian.updated_at.replace(tzinfo=None)!=body.guardian_updated_at.replace(tzinfo=None):
        raise HTTPException(409,'Guardian details changed in Guest List. Refresh before editing.')
    if shared.is_junior(event,guardian):raise HTTPException(400,'A junior cannot be an adult guardian')
    if body.guardian_guest_id and body.guardian_guest_id!=guardian.id:raise HTTPException(409,'Remove this link before choosing a different guardian')
    guardian.first_name,guardian.last_name=shared.split_name(body.name)
    guardian.email=str(body.email) if body.email else None;guardian.phone=body.phone;guardian.sms_consent=body.sms_consent
    for k,v in body.model_dump(mode='json',exclude={'version','guardian_guest_id','guardian_updated_at'}).items():setattr(contact,k,v)
    shared.set_authorization(event,child,guardian.id,body.relationship,body.pickup_authorized)
    contact.verified_by=actor.id
    tick(child)
    await audit(db,event,child,actor,'contact',request_id='contact-update:'+child.id+':'+str(child.version))
    await db.commit()
    return {'id':contact.id}


@router.delete('/children/{child_id}/contacts/{contact_id}',status_code=204)
async def contact_remove(event_id: str, child_id: str, contact_id: str, db=Depends(get_db), actor=Depends(require_event_member)):
    event,_,_,_=await access(event_id,actor,db,roles=['intake','supervisor'])
    child=await child_for(event_id,child_id,db,True)
    contact=await db.scalar(select(JuniorContact).where(JuniorContact.id==contact_id,JuniorContact.child_id==child.id))
    if not contact:raise HTTPException(404,'Contact not found')
    shared.set_authorization(event,child,contact.guardian_guest_id,contact.relationship,False)
    await db.delete(contact)
    tick(child)
    await audit(db,event,child,actor,'contact',request_id='remove-contact:'+contact.id)
    await db.commit()


class PickupCollectorIn(BaseModel):
    name: str = Field(min_length=1,max_length=255)
    phone: str = Field(pattern=r'^\+[1-9]\d{7,14}$')
    relationship: str = Field(min_length=1,max_length=30)
    adult_verified: bool = False
    authorization_confirmed: bool = False

    @field_validator('name','relationship')
    @classmethod
    def nonblank(cls,value):
        if not value.strip():raise ValueError('Collector name and relationship are required')
        return value.strip()


class ActionIn(BaseModel):
    request_id: str = Field(min_length=8,max_length=80)
    version: int
    action: Literal['convention_checkin','dropoff','screening','assign_wristband','clear_allergy','clear_accommodation','classroom','clinic','other','return','outing_depart','outing_return','release']
    adult_name: str | None = Field(default=None,max_length=255)
    relationship: Relationship | None = None
    phone: str | None = Field(default=None,pattern=r'^\+[1-9]\d{7,14}$')
    adult_verified: bool = False
    contact_id: str | None = None
    new_collector: PickupCollectorIn | None = None
    verify_existing_collector: bool = False
    collector_adult_verified: bool = False
    collector_authorization_confirmed: bool = False
    identity_checked: bool = False
    reuse_previous_screening: bool = False
    returning_bands_checked: bool = False
    returning_dropoff_token: str | None = Field(default=None,min_length=64,max_length=64)
    allergy: bool | None = None
    accommodation: bool | None = None
    notes: str | None = Field(default=None,max_length=2000)
    wristband_assigned: bool = False
    screening_wristband_assigned: bool = False
    allergy_handling: Literal['refer','complete_here'] = 'refer'
    accommodation_handling: Literal['refer','complete_here'] = 'refer'
    allergy_wristband_assigned: bool = False
    accommodation_wristband_assigned: bool = False
    allergy_notes: str | None = Field(default=None,max_length=2000)
    accommodation_notes: str | None = Field(default=None,max_length=2000)
    session_id: str | None = Field(default=None,max_length=36)
    outing_id: str | None = None
    programme_date: str | None = Field(default=None,pattern=r'^\d{4}-\d{2}-\d{2}$')


@router.post('/children/{child_id}/actions')
async def action(event_id: str, child_id: str, body: ActionIn, background_tasks: BackgroundTasks, db=Depends(get_db), actor=Depends(require_event_member)):
    event,config,role,_=await access(event_id,actor,db,roles=['scanner','intake','support','supervisor'])
    if not can(role,permissions.action_permission(body.action)):raise HTTPException(403,'Permission for this child movement is required')
    if body.new_collector:
        if body.action!='release':raise HTTPException(400,'New collector details are only used for final pickup')
        if not can(role,'children'):raise HTTPException(403,'Add/correct children and guardians permission is required to authorize a new collector')
        if body.contact_id:raise HTTPException(400,'Choose an existing collector or enter a new collector, not both')
    if body.verify_existing_collector:
        if body.action!='release' or body.new_collector or not body.contact_id:raise HTTPException(400,'Choose a saved collector for pickup verification')
        if not can(role,'children'):raise HTTPException(403,'Add/correct children and guardians permission is required to verify a saved collector')
        if not body.collector_adult_verified or not body.collector_authorization_confirmed:raise HTTPException(400,'Confirm the saved collector is an adult and authorized by the parent or guardian')
    child=await child_for(event_id,child_id,db,True)
    prior=await db.scalar(select(JuniorMovement).where(JuniorMovement.event_id==event_id,JuniorMovement.request_id==body.request_id))
    if prior:
        if prior.child_id!=child_id or prior.action!=body.action:
            raise HTTPException(409,'Request ID was already used for another operation')
        if body.new_collector and (prior.adult_name!=body.new_collector.name or prior.phone!=body.new_collector.phone or prior.relationship!=body.new_collector.relationship):raise HTTPException(409,'This pickup request was used for different collector details')
        if body.action=='dropoff' and prior.session_id!=body.session_id:raise HTTPException(409,'This request belongs to a different session. Refresh before continuing.')
        if body.action=='dropoff' and (prior.programme_date or days.day(event,prior.occurred_at))!=days.day(event):
            raise HTTPException(409,'That drop-off request belongs to a previous day. Refresh and record a new drop-off for today.')
        return output_child(child,role)
    check_version(child,body.version)
    before=child.location
    a=body.action
    details={}
    today=days.day(event)
    if days.view(child,event)['prior_day_unresolved'] and not can(role,'reconcile'):
        raise HTTPException(409,'Previous-day custody is still open. Ask a supervisor to reconcile it before today’s drop-off.')
    from ..services import junior_screening
    returning=None
    if body.reuse_previous_screening:
        if a!='dropoff':raise HTTPException(400,'Saved screening can only be reused for a new drop-off')
        if not body.identity_checked or not body.returning_bands_checked:raise HTTPException(400,'Confirm the guardian is present and all required bands were checked today')
        from ..services.junior_returning import plan as returning_plan
        returning=await returning_plan(event,child,config,role,db)
        if not returning['available'] or returning.get('token')!=body.returning_dropoff_token:raise HTTPException(409,'Saved drop-off details changed or need review. Refresh and use the full form.')
        values={'contact_id':returning['guardian']['id'],'screening_wristband_assigned':True,'adult_verified':True}
        for key in ('allergy','accommodation'):
            positive=getattr(child,key);values[key]=positive;values[key+'_handling']='complete_here' if positive else 'refer';values[key+'_wristband_assigned']=positive;values[key+'_notes']=getattr(child,key+'_notes') if positive else None
        body=body.model_copy(update=values)
    completed=junior_screening.completion(body,role) if a in ('dropoff','screening') else {}
    selected_session=None
    if a=='dropoff':
        if programme.settings(event).get('sessions_required') and not body.session_id:raise HTTPException(409,'Choose the programme session for this drop-off')
        if body.session_id:selected_session=await programme.validate_session(event,child,body.session_id,db)
    elif body.session_id and body.session_id!=child.session_id:raise HTTPException(409,'This child is in a different custody session')
    complete_classroom=a=='dropoff' and (event.setup_preferences or {}).get('junior_dropoff_classroom_receipt_enabled') is True
    if complete_classroom:
        if not can(role,'movements'):raise HTTPException(403,'Classroom movement permission is required for drop-off with classroom receipt')
        if not config or not child.classroom or child.classroom not in config.classrooms:
            raise HTTPException(409,'Confirm classroom assignment at the help desk before drop-off')
    newly_admitted=False
    if a in ('dropoff','convention_checkin'):
        guest=await db.get(Guest,child.guest_id)
        if not shared.is_junior(event,guest):raise HTTPException(409,'Confirm junior status in Guest List before a new drop-off')
        if body.programme_date and body.programme_date!=today:raise HTTPException(409,'The event day changed. Refresh and record today’s drop-off.')
        if event.daily_checkin_enabled and not (days.day(event,event.event_date)<=today<=days.day(event,event.event_end_date or event.event_date)):
            raise HTTPException(409,'Attendance can only be recorded on an event date. Check the event schedule before proceeding.')
        if a=='convention_checkin':
            if before not in ('not_arrived','released'):raise HTTPException(409,'Child is already in JP custody')
            if not body.identity_checked:raise HTTPException(400,'Verify the child’s convention registration in person')
        else:
            if config and config.dropoff_start_date:
                if today<config.dropoff_start_date:raise HTTPException(409,'Convention check-in only today. JP drop-off starts on '+config.dropoff_start_date+'.')
                if not guest.admitted:raise HTTPException(409,'Check this child into the convention before recording JP drop-off.')
            if before not in ('not_arrived','released'):raise HTTPException(409,'Child is already in JP custody; reconcile the previous handoff before a new drop-off')
            adult_name,relationship,phone=body.adult_name,body.relationship,body.phone
            dropoff_contact=None
            if body.contact_id:
                dropoff_contact=await db.scalar(select(JuniorContact).where(JuniorContact.id==body.contact_id,JuniorContact.child_id==child.id))
                if not dropoff_contact or not await shared.refresh_contact(event,child,dropoff_contact,db):
                    raise HTTPException(409,'This guardian is no longer linked to this child. Refresh and choose the person present.')
                adult_name=dropoff_contact.name
                relationship=dropoff_contact.relationship
                phone=dropoff_contact.phone
            if not adult_name or not adult_name.strip() or not relationship or not body.identity_checked:
                raise HTTPException(400,'Record the dropping-off adult, relationship and staff verification')
            if relationship=='adult_sibling' and not body.adult_verified:
                raise HTTPException(400,'Verify sibling is 18 or older')
        from .scanner import checkin_guard,perform_admission
        blocked=await checkin_guard(event,actor,db,guest=guest,operation='checkin')
        if blocked:raise HTTPException(409,'Convention check-in: '+blocked.message)
        if guest.rsvp_status=='declined':raise HTTPException(409,'Convention check-in: This ticket has been cancelled and cannot be admitted.')
        if not guest.admitted:
            admission=await perform_admission(guest,event,background_tasks,db,commit=False,notifications=False,broadcast_event=False)
            if admission.status not in ('admitted','already_admitted'):
                raise HTTPException(409,'Convention check-in: '+admission.message)
            newly_admitted=admission.status=='admitted'
        from ..models import AttendanceRecord
        from sqlalchemy.exc import IntegrityError
        existing=await db.scalar(select(AttendanceRecord).where(AttendanceRecord.event_id==event_id,AttendanceRecord.guest_id==guest.id,AttendanceRecord.scope=='daily',AttendanceRecord.scope_key==today))
        if not existing:
            try:
                async with db.begin_nested():
                    db.add(AttendanceRecord(event_id=event_id,guest_id=guest.id,scope='daily',scope_key=today,recorded_at=days.utcnow(),recorded_by=actor.id))
                    await db.flush()
            except IntegrityError:
                if not await db.scalar(select(AttendanceRecord.id).where(AttendanceRecord.event_id==event_id,AttendanceRecord.guest_id==guest.id,AttendanceRecord.scope=='daily',AttendanceRecord.scope_key==today)):raise
        child._convention_admitted=True
        if a=='dropoff':
            child.session_id=selected_session.id if selected_session else None
            child.programme_date=today
            child._programme_today=today
            child.screening_wristband_assigned=body.screening_wristband_assigned
            child.allergy=body.allergy
            child.accommodation=body.accommodation
            child.allergy_cleared=False
            child.accommodation_cleared=False
            junior_screening.apply_completion(child,completed)
            details={'adult_name':adult_name.strip(),'relationship':relationship,'phone':phone,'contact_id':dropoff_contact.id if dropoff_contact else None}
    elif a=='screening':
        if before not in ('reception','support_desk'):raise HTTPException(409,'Screening requires a child at reception or support desk')
        if body.allergy is None or body.accommodation is None:raise HTTPException(400,'Answer both screening questions')
        child.screening_wristband_assigned=bool(child.screening_wristband_assigned or body.screening_wristband_assigned)
        child.allergy=body.allergy
        child.accommodation=body.accommodation
        child.allergy_cleared=False
        child.accommodation_cleared=False
        junior_screening.apply_completion(child,completed)
    elif a=='assign_wristband':
        if before not in ('reception','support_desk'):raise HTTPException(409,'Record screening wristbands at reception or the support desk')
        if child.allergy is None or child.accommodation is None:raise HTTPException(409,'Complete both screening questions before recording the screening wristband')
        if not body.screening_wristband_assigned:raise HTTPException(400,'Confirm the standard screening wristband was physically assigned')
        if child.screening_wristband_assigned:raise HTTPException(409,'The screening wristband is already recorded')
        child.screening_wristband_assigned=True
    elif a in ('clear_allergy','clear_accommodation'):
        if not can(role,'support'):raise HTTPException(403,'Support desk permission required')
        field='allergy' if a=='clear_allergy' else 'accommodation'
        if before!='support_desk' or not getattr(child,field):raise HTTPException(409,'No matching desk referral pending')
        if getattr(child,field+'_cleared'):raise HTTPException(409,'This referral is already cleared')
        if not body.notes or not body.notes.strip() or not body.wristband_assigned:
            raise HTTPException(400,'Record restricted desk details and confirm wristband assignment')
        setattr(child,field+'_notes',body.notes.strip())
        setattr(child,field+'_cleared',True)
    elif a=='classroom':
        config=await db.get(JuniorConfig,event_id)
        if not child.classroom or child.classroom not in config.classrooms:
            raise HTTPException(409,'Confirm classroom assignment at the help desk first')
        if before not in ('reception','support_desk'):raise HTTPException(409,'Record return to JP before classroom arrival')
        if child.allergy is None or child.accommodation is None:raise HTTPException(409,'Complete both screening questions first')
        if (child.allergy and not child.allergy_cleared) or (child.accommodation and not child.accommodation_cleared):
            raise HTTPException(409,'Complete all support-desk referrals and wristbands first')
        if not child.screening_wristband_assigned:
            raise HTTPException(409,'Assign and record the standard screening wristband before classroom arrival')
        child.location='classroom'
    elif a in ('clinic','other'):
        if before not in ('classroom','reception','support_desk'):raise HTTPException(409,'Child must be present in JP')
        if not body.adult_name or not body.adult_name.strip():raise HTTPException(400,'Record the accompanying adult')
        if a=='other' and (not body.notes or not body.notes.strip()):raise HTTPException(400,'Specify the temporary departure reason')
        child.location=a
        details={'adult_name':body.adult_name.strip(),'notes':body.notes}
    elif a=='return':
        if before not in ('clinic','other'):raise HTTPException(409,'Use outing return for children on an outing')
        child.location='reception'
    elif a in ('outing_depart','outing_return'):
        if not body.outing_id:raise HTTPException(400,'Select the outing')
        outing=await db.scalar(select(JuniorOuting).where(JuniorOuting.id==body.outing_id,JuniorOuting.event_id==event_id).with_for_update())
        member=await db.get(JuniorOutingMember,(body.outing_id,child_id))
        if not outing or outing.closed or not member:raise HTTPException(409,'Child must be on an open, permission-verified outing roster')
        if a=='outing_depart':
            from ..services.junior_outing_source import require_departure
            await require_departure(event,child,outing,member,db)
            today=days.day(event)
            if outing.outing_date!=today:raise HTTPException(409,'Outing departure is only available on its scheduled date')
            if before!='classroom' or member.departed_at:raise HTTPException(409,'Child must be in class and not already departed')
            member.departed_at=datetime.utcnow()
            child.location='outing'
        else:
            if before!='outing' or not member.departed_at or member.returned_at:raise HTTPException(409,'No outstanding outing departure')
            member.returned_at=datetime.utcnow()
            child.location='reception'
        details={'notes':'Outing '+outing.id}
    elif a=='release':
        if before not in ('classroom','reception','support_desk'):raise HTTPException(409,'Reconcile temporary departures or outings before final release')
        if not body.identity_checked:raise HTTPException(400,'Staff must verify the collecting adult in person')
        if body.new_collector:
            collector=body.new_collector
            if not collector.adult_verified or not collector.authorization_confirmed:
                raise HTTPException(400,'Confirm this person is an adult and that the parent or guardian authorized them to collect this child')
            contact=await add_contact(event,child,ContactIn(name=collector.name,phone=collector.phone,relationship=collector.relationship,adult_verified=True,pickup_authorized=True,notify=False),actor,db)
            await db.flush()
            db.add(JuniorAudit(event_id=event_id,actor_id=actor.id,action='collector_authorized_at_pickup',detail={'child_id':child.id,'contact_id':contact.id,'authorization_confirmed':True,'adult_verified':True}))
        else:
            contact=await db.scalar(select(JuniorContact).where(JuniorContact.child_id==child_id,JuniorContact.id==body.contact_id))
        if contact and body.verify_existing_collector:
            guardian=await db.get(Guest,contact.guardian_guest_id) if contact.guardian_guest_id else None
            if not guardian or guardian.event_id!=event_id or shared.is_junior(event,guardian):raise HTTPException(409,'The saved adult guardian link is no longer valid. Refresh or ask the help desk.')
            contact.name=shared.person_name(guardian);contact.email=guardian.email;contact.phone=guardian.phone
            contact.adult_verified=True;contact.pickup_authorized=True;contact.verified_by=actor.id
            shared.set_authorization(event,child,guardian.id,contact.relationship,True)
            db.add(JuniorAudit(event_id=event_id,actor_id=actor.id,action='collector_authorized_at_pickup',detail={'child_id':child.id,'contact_id':contact.id,'existing_contact':True,'authorization_confirmed':True,'adult_verified':True}))
        if not contact or not contact.pickup_authorized or not contact.adult_verified:
            raise HTTPException(409,'An authorized adult collector is required. Ask the help desk to resolve missing authorization.')
        if not body.identity_checked:raise HTTPException(400,'Staff must verify the collecting adult in person')
        child.location='released'
        details={'adult_name':contact.name,'relationship':contact.relationship,'phone':contact.phone,'contact_id':contact.id}
    tick(child)
    if returning:
        import json
        details['notes']=json.dumps({'returning_dropoff':True,'previous_day':returning['previous_day'],'confirmed_today':days.day(event),'guardian_identity_and_required_bands_checked':True,'screening_confirmed_unchanged':True})
        db.add(JuniorAudit(event_id=event_id,actor_id=actor.id,action='returning_dropoff_confirmed',detail={'child_id':child.id,'previous_day':returning['previous_day'],'programme_date':days.day(event),'confirmation':'Staff confirmed unchanged screening, guardian present and required bands checked today'}))
    movement=await audit(db,event,child,actor,a,request_id=body.request_id,before=before,**details)
    if complete_classroom and child.location=='reception' and child.allergy is not None and child.accommodation is not None and child.screening_wristband_assigned and not ((child.allergy and not child.allergy_cleared) or (child.accommodation and not child.accommodation_cleared)):
        import uuid
        child.location='classroom'
        receipt_id=str(uuid.uuid5(uuid.NAMESPACE_URL,'jp-dropoff-classroom:'+event_id+':'+child_id+':'+body.request_id))
        await audit(db,event,child,actor,'classroom',request_id=receipt_id,before='reception',notes='Classroom handover completed with physical drop-off.')
    await db.commit()
    if a=='dropoff' and (event.setup_preferences or {}).get('junior_returning_dropoff_enabled') is True:
        from ..services.junior_outbox import dispatch_movement_sms
        background_tasks.add_task(dispatch_movement_sms,movement.id)
    if newly_admitted:
        from . import broadcast
        background_tasks.add_task(broadcast,event_id,{'type':'admitted','guest_id':child.guest_id,'name':child.name,'email':guest.email,'admitted_at':guest.admitted_at.isoformat() if guest.admitted_at else None,'is_walk_in':bool(guest.is_walk_in)})
    return output_child(child,role)


class OutingIn(BaseModel):
    name: str = Field(min_length=1,max_length=255)
    outing_date: date
    child_ids: list[str] = Field(min_length=1,max_length=1000)
    permission_verified: bool


@router.post('/outings',status_code=201)
async def outing_add(event_id: str, body: OutingIn, db=Depends(get_db), actor=Depends(require_event_member)):
    event,_,_,_=await access(event_id,actor,db,permission='outings')
    await shared.roster(event,db)
    if not body.permission_verified:raise HTTPException(400,'Verify outing permission for every selected child')
    if not body.name.strip():raise HTTPException(400,'Outing name required')
    ids=set(body.child_ids)
    rows=(await db.scalars(select(JuniorChild.id).where(JuniorChild.event_id==event_id,JuniorChild.retired_at.is_(None),JuniorChild.id.in_(ids)))).all()
    if set(rows)!=ids:raise HTTPException(400,'All children must belong to this event')
    outing=JuniorOuting(event_id=event_id,name=body.name.strip(),outing_date=body.outing_date.isoformat())
    db.add(outing)
    await db.flush()
    for child_id in ids:db.add(JuniorOutingMember(outing_id=outing.id,child_id=child_id,permission_verified_by=actor.id))
    db.add(JuniorAudit(event_id=event_id,actor_id=actor.id,action='outing_created',detail={'outing_id':outing.id,'name':outing.name,'child_ids':sorted(ids),'date':outing.outing_date,'permission_verified':True}))
    await db.commit()
    return {'id':outing.id}


@router.get('/outings')
async def outings(event_id: str, db=Depends(get_db), actor=Depends(require_event_member)):
    event,_,role,_=await access(event_id,actor,db,write=False)
    if not can(role,'view_children'):raise HTTPException(403,'Permission to view children is required')
    await shared.roster(event,db)
    from ..services import junior_outing_team
    result=[]
    for outing in (await db.scalars(select(JuniorOuting).where(JuniorOuting.event_id==event_id))).all():
        members=(await db.execute(select(JuniorOutingMember,JuniorChild.name).join(JuniorChild,JuniorChild.id==JuniorOutingMember.child_id).where(JuniorOutingMember.outing_id==outing.id))).all()
        result.append({'id':outing.id,'name':outing.name,'date':outing.outing_date,'closed':outing.closed,'expected':len(members),
            'departed':sum(bool(m.departed_at) for m,_ in members),'returned':sum(bool(m.returned_at) for m,_ in members),
            'outstanding':[{'id':m.child_id,'name':name} for m,name in members if m.departed_at and not m.returned_at],
            'staff_team':await junior_outing_team.summary(event,outing,db),
            'members':[{'id':m.child_id,'name':name,'departed_at':m.departed_at,'returned_at':m.returned_at,'source_managed':m.source_managed,'source_authorized':m.source_authorized} for m,name in members]})
    await db.commit()
    return result


@router.post('/outings/{outing_id}/close')
async def outing_close(event_id: str, outing_id: str, db=Depends(get_db), actor=Depends(require_event_member)):
    await access(event_id,actor,db,permission='outings')
    outing=await db.scalar(select(JuniorOuting).where(JuniorOuting.id==outing_id,JuniorOuting.event_id==event_id).with_for_update())
    if not outing:raise HTTPException(404,'Outing not found')
    pending=await db.scalar(select(JuniorOutingMember.child_id).where(JuniorOutingMember.outing_id==outing_id,JuniorOutingMember.departed_at.is_not(None),JuniorOutingMember.returned_at.is_(None)).limit(1))
    if pending:raise HTTPException(409,'Reconcile all outstanding children before closing the outing')
    outing.closed=True
    db.add(JuniorAudit(event_id=event_id,actor_id=actor.id,action='outing_closed',detail={'outing_id':outing.id}))
    await db.commit()
    return {'closed':True}


@router.get('/notifications')
async def notifications(event_id: str, db=Depends(get_db), actor=Depends(require_event_member)):
    await access(event_id,actor,db,permission='messages',write=False)
    rows=(await db.scalars(select(JuniorNotification).where(JuniorNotification.event_id==event_id).order_by(JuniorNotification.created_at.desc(),JuniorNotification.id.desc()).limit(300))).all()
    return [{k:getattr(row,k) for k in ('id','movement_id','attention_request_id','channel','recipient','body','status','error','provider_id','created_at')} for row in rows]


@router.get('/notifications/history')
async def notification_history(event_id: str, before_id: str | None = None,
                               limit: int = Query(100,ge=1,le=300), db=Depends(get_db), actor=Depends(require_event_member)):
    await access(event_id,actor,db,permission='messages',write=False)
    rows,cursor=await history_page(db,JuniorNotification,[JuniorNotification.event_id==event_id],
        JuniorNotification.created_at,before_id=before_id,limit=limit)
    return {'items':[{k:getattr(row,k) for k in ('id','movement_id','attention_request_id','channel','recipient','body','status','error','provider_id','created_at')} for row in rows],
            'next_cursor':cursor}


@router.post('/notifications/{notification_id}/retry')
async def retry_notice(event_id: str, notification_id: str, db=Depends(get_db), actor=Depends(require_event_member)):
    event,config,_,_=await access(event_id,actor,db,permission='messages')
    row=await db.scalar(select(JuniorNotification).where(JuniorNotification.id==notification_id,JuniorNotification.event_id==event_id).with_for_update())
    if not row:raise HTTPException(404,'Notification not found')
    if row.attention_request_id:
        raise HTTPException(409,'Review the child’s current attention need and create a new parent attention request.')
    from ..services.junior_notification_policy import guardian_actions, guardian_channels
    movement=await db.get(JuniorMovement,row.movement_id) if row.movement_id else None
    if not movement or movement.action not in guardian_actions(event):
        raise HTTPException(409,'This staff update belongs in history and cannot be sent to guardians')
    if row.channel not in guardian_channels(event):raise HTTPException(409,'This channel is disabled by the guardian movement policy')
    if row.status not in ('setup_required','paused') or row.attempted_at:
        raise HTTPException(409,'Only unattempted notices may be queued. Reconcile attempted provider outcomes first.')
    if (datetime.utcnow()-row.created_at).total_seconds()>86400:raise HTTPException(409,'This historical notice has expired')
    if not config.notifications_enabled:raise HTTPException(409,'Guardian sending is paused')
    contact=await db.get(JuniorContact,row.contact_id) if row.contact_id else None
    if contact:
        child=await child_for(event_id,contact.child_id,db)
        await shared.refresh_contact(event,child,contact,db)
    if not contact or not contact.notify:raise HTTPException(409,'Resolve guardian notification contact first')
    recipient=getattr(contact,'email' if row.channel=='email' else 'phone')
    if not recipient or (row.channel=='sms' and not contact.sms_consent):raise HTTPException(409,'Contact details and SMS permission must be complete')
    row.recipient=recipient;row.status='queued';row.error=None
    await db.commit()
    return {'status':'queued'}


from .junior_inventory import router as inventory_router
router.include_router(inventory_router)


from .junior_volunteers import router as volunteer_router
router.include_router(volunteer_router)

from .junior_team import router as team_router
router.include_router(team_router)

from .junior_attention import router as attention_router
router.include_router(attention_router)

from .junior_message_templates import router as message_templates_router
router.include_router(message_templates_router)

from .junior_broadcasts import router as broadcasts_router
router.include_router(broadcasts_router)

from .junior_reports import router as reports_router
router.include_router(reports_router)

from .junior_participant_source import router as participant_source_router
router.include_router(participant_source_router)

from .junior_outing_source import router as outing_source_router
router.include_router(outing_source_router)


@router.get('/children/{child_id}/outing-qualification')
async def child_outing_qualification(event_id:str,child_id:str,db=Depends(get_db),actor=Depends(require_event_member)):
    event,_,role,_=await access(event_id,actor,db,write=False)
    if not can(role,'view_children'):raise HTTPException(403,'Permission to view children is required')
    child=await db.scalar(select(JuniorChild).where(JuniorChild.event_id==event_id,JuniorChild.id==child_id,JuniorChild.retired_at.is_(None)))
    guest=await db.get(Guest,child.guest_id) if child and child.guest_id else None
    if not child or not guest or not shared.is_junior(event,guest):raise HTTPException(404,'Active child not found')
    from ..services.junior_outing_source import child_qualifications
    return {'qualification':(await child_qualifications(event,db)).get(child_id)}

from .junior_team_source import router as team_source_router
router.include_router(team_source_router)

from .junior_guardian_badges import router as guardian_badges_router
router.include_router(guardian_badges_router)

from .junior_outing_team import router as outing_team_router
router.include_router(outing_team_router)
