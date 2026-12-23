"""Explicit outing/shift links. Assigning a team never records physical attendance."""
import re
from sqlalchemy import select
from fastapi import HTTPException
from ..junior_models import JuniorOuting,JuniorOutingMember,JuniorVolunteerShift as Shift,JuniorVolunteerProfile as Profile
from ..models import EventUser
from .junior_volunteers import team_member
from . import junior_schedule as schedule

def planned_for(shift,outing,event):
    from zoneinfo import ZoneInfo
    from datetime import timezone
    return bool(shift.enabled and not shift.plan.get('classroom') and re.search(r'outing|chaperone',shift.station,re.I) and shift.starts_at.replace(tzinfo=timezone.utc).astimezone(ZoneInfo(event.timezone or 'UTC')).date().isoformat()==outing.outing_date)

async def members(event,outing,db,ids):
    result=[]
    for identity in ids:
        shift=await db.get(Shift,identity)
        if not shift or shift.event_id!=event.id:
            result.append({'shift_id':identity,'name':'Assignment unavailable','valid':False,'status':'Review assignment'});continue
        eu=await db.get(EventUser,shift.event_user_id);user=await team_member(event,shift,db) if eu and eu.event_id==event.id else None;profile=await db.get(Profile,shift.event_user_id)
        valid=bool(user and user.is_active and eu.event_id==event.id and profile and planned_for(shift,outing,event))
        result.append({'shift_id':shift.id,'event_user_id':shift.event_user_id,'name':profile.name if profile else user.name if user else 'Former staff','staff_type':profile.staff_type if profile else None,'starts_at':shift.starts_at.isoformat()+'Z','ends_at':shift.ends_at.isoformat()+'Z','checked_in_at':shift.checked_in_at.isoformat()+'Z' if shift.checked_in_at else None,'checked_out_at':shift.checked_out_at.isoformat()+'Z' if shift.checked_out_at else None,'valid':valid,'version':shift.version,'status':'Review assignment' if not valid else 'Finished' if shift.checked_out_at else 'On duty' if shift.checked_in_at else 'Not arrived'})
    return result

async def summary(event,outing,db):
    await schedule.load_state(event,db);record=schedule.state(event).get('outing_teams',{}).get(outing.id,{})
    people=await members(event,outing,db,record.get('shift_ids',[]))
    for person in people:person['handover_classroom']=record.get('handover_classrooms',{}).get(person['shift_id'])
    return {'timezone':event.timezone or 'UTC','version':record.get('version',0),'source_label':record.get('source_label',''),'handover_note':record.get('handover_note',''),'handover_classrooms':record.get('handover_classrooms',{}),'members':people,'scheduled_count':len(people),'on_duty_count':sum(bool(p['valid'] and p.get('checked_in_at') and not p.get('checked_out_at')) for p in people),'assignments_valid':bool(people) and all(p['valid'] for p in people)}

async def checkout_guard(event,shift,db):
    await schedule.load_state(event,db)
    for outing_id,team in schedule.state(event).get('outing_teams',{}).items():
        if shift.id not in team.get('shift_ids',[]):continue
        outing=await db.get(JuniorOuting,outing_id)
        if not outing or outing.event_id!=event.id:continue
        pending=await db.scalar(select(JuniorOutingMember.child_id).where(JuniorOutingMember.outing_id==outing_id,JuniorOutingMember.departed_at.is_not(None),JuniorOutingMember.returned_at.is_(None)).limit(1))
        if pending:raise HTTPException(409,'Children are still awaiting return from this outing. Reconcile every return before the outing team finishes its shifts.')
