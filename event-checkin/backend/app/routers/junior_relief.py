from datetime import datetime
import uuid
from fastapi import APIRouter,Depends,HTTPException
from pydantic import BaseModel,Field
from sqlalchemy import select
from ..auth import require_event_member
from ..database import get_db
from ..junior_models import JuniorAudit,JuniorVolunteerShift as Shift,JuniorVolunteerProfile as Profile
from ..services import junior_schedule as schedule,junior_pods as pods,junior_team as service
router=APIRouter(prefix='/relief')
class RequestIn(BaseModel):
    request_id:str=Field(min_length=8,max_length=80)
    outgoing_shift_id:str
    version:int
class ChangeIn(BaseModel):
    version:int
    incoming_shift_id:str|None=None
    physically_present:bool=False
    headcount:int|None=Field(default=None,ge=0,le=10000)
    snapshot_token:str|None=None
async def ctx(event_id,actor,db,admin=False):
    from .junior_team import my_context,context
    value=await context(event_id,actor,db) if admin else await my_context(event_id,actor,db,True)
    await schedule.load_state(value[0],db)
    return value

def save(event,db,actor,data,row,action):
    rows=list(data.get('reliefs',[]));rows=[row if r['id']==row['id'] else r for r in rows]
    if not any(r['id']==row['id'] for r in rows):rows.append(row)
    schedule.store(event,{**data,'reliefs':rows});db.add(JuniorAudit(event_id=event.id,actor_id=actor.id,action=action,detail=row))
@router.post('')
async def request(event_id:str,body:RequestIn,db=Depends(get_db),actor=Depends(require_event_member)):
    from .junior_team import duty
    event,cfg,role,admin=await ctx(event_id,actor,db);s,u=await duty(db,event,body.outgoing_shift_id,actor,admin);data=schedule.state(event)
    old=next((r for r in data.get('reliefs',[]) if r['request_id']==body.request_id),None)
    if old:
        if old['outgoing_shift_id']!=s.id:raise HTTPException(409,'Request ID already used for a different shift')
        return old
    if not s.plan.get('classroom') or not s.enabled or not s.checked_in_at or s.checked_out_at or s.version!=body.version:raise HTTPException(409,'Check in to your current classroom shift before requesting relief')
    if any(r['outgoing_shift_id']==s.id for r in pods.active_reliefs(data)):raise HTTPException(409,'A relief request is already active')
    row={'id':str(uuid.uuid4()),'request_id':body.request_id,'outgoing_shift_id':s.id,'outgoing_user_id':u.id,'outgoing_name':u.name,'classroom':s.plan['classroom'],'status':'requested','version':1,'created_at':pods.iso(datetime.utcnow()),'outgoing_version':s.version}
    save(event,db,actor,data,row,'staff_relief_requested');await db.commit();return row
@router.post('/{relief_id}/{action}')
async def change(event_id:str,relief_id:str,action:str,body:ChangeIn,db=Depends(get_db),actor=Depends(require_event_member)):
    from .junior_team import duty
    if action not in ('dispatch','arrive','return','cancel'):raise HTTPException(404,'Unknown relief action')
    event,cfg,role,admin=await ctx(event_id,actor,db,action=='dispatch');data=schedule.state(event);old=next((r for r in data.get('reliefs',[]) if r['id']==relief_id),None)
    if not old:raise HTTPException(404,'Relief request not found in this event')
    row=dict(old)
    if body.version!=row['version']:raise HTTPException(409,'Relief changed. Refresh before continuing.')
    s,u=await duty(db,event,row['outgoing_shift_id'],actor,True)
    if not s.enabled or not s.checked_in_at or s.checked_out_at or s.version!=row['outgoing_version']:raise HTTPException(409,'Outgoing shift changed or finished')
    if action=='dispatch':
        if row['status']!='requested':raise HTTPException(409,'This request has already been assigned')
        view=await pods.project(event,cfg,db);p=next((p for p in view['available_floaters'] if p['id']==body.incoming_shift_id),None)
        if not p or p['event_user_id']==s.event_user_id:raise HTTPException(409,'Choose an available, checked-in floater')
        profile=await db.get(Profile,s.event_user_id);cover=pods.role(s,profile)
        if cover=='lead' and not p['qualified_lead']:raise HTTPException(409,'A Lead teacher needs a teacher-qualified relief person')
        row.update(status='assigned',incoming_shift_id=p['id'],incoming_user_id=p['user_id'],incoming_name=p['name'],incoming_version=p['version'],cover_role=cover)
    elif action=='arrive':
        if row['status']!='assigned' or row.get('incoming_user_id')!=actor.id:raise HTTPException(403,'Only the dispatched floater can confirm arrival')
        incoming,who=await duty(db,event,row['incoming_shift_id'],actor)
        if not incoming.enabled or not incoming.checked_in_at or incoming.checked_out_at or incoming.version!=row['incoming_version']:raise HTTPException(409,'Floater shift changed or finished')
        profile=await db.get(Profile,incoming.event_user_id)
        if row['cover_role']=='lead' and (not profile or profile.staff_type!='teacher'):raise HTTPException(409,'Lead relief requires a currently qualified teacher')
        snap=await service.snapshot(db,event,row['classroom'])
        if not body.physically_present or body.headcount!=snap['expected_count'] or body.snapshot_token!=snap['token']:raise HTTPException(409,'Confirm physical arrival and the current classroom headcount')
        row.update(status='on_break',arrived_at=pods.iso(datetime.utcnow()),headcount=body.headcount)
    elif action=='return':
        if actor.id!=row['outgoing_user_id'] or row['status']!='on_break':raise HTTPException(403,'Only the outgoing staff member can confirm their return')
        if not body.physically_present:raise HTTPException(400,'Confirm you are physically back in the room')
        row.update(status='returned',returned_at=pods.iso(datetime.utcnow()))
    else:
        if not admin and actor.id!=row['outgoing_user_id']:raise HTTPException(403,'Ask the requester or event administrator to cancel')
        if row['status'] not in ('requested','assigned'):raise HTTPException(409,'Confirm physical return before ending active relief')
        row['status']='cancelled'
    row['version']+=1;save(event,db,actor,data,row,'staff_relief_'+action);await db.commit();return row
