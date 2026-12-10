"""Explicit event-local duplicate cleanup; similar names never establish identity."""
import re
from difflib import SequenceMatcher
from fastapi import APIRouter,Depends,HTTPException
from pydantic import BaseModel,Field
from sqlalchemy import select
from ..auth import require_event_member
from ..database import get_db
from ..models import EventUser,User,Membership
from ..junior_models import JuniorVolunteerProfile as Profile,JuniorVolunteerShift as Shift,JuniorVolunteerHandover as Handover,JuniorVolunteerMessage as Message,JuniorAudit
from ..services.junior_schedule import normal
router=APIRouter(prefix='/duplicates')
@router.get('')
async def candidates(event_id:str,db=Depends(get_db),actor=Depends(require_event_member)):
    from .junior_team import roster,context
    await context(event_id,actor,db,admin=True,write=False)
    people=(await roster(event_id,db,actor))['people'];pairs=[]
    for i,a in enumerate(people):
        for b in people[i+1:]:
            same_phone=bool(a.get('phone') and a['phone']==b.get('phone'))
            similarity=SequenceMatcher(None,normal(a['name']),normal(b['name'])).ratio()
            if same_phone or similarity>=.84:pairs.append({'first':a,'second':b,'reason':'Shared phone number' if same_phone else 'Similar names','contacts_differ':a['email'].lower()!=b['email'].lower() or a.get('phone')!=b.get('phone')})
    return {'candidates':pairs}
class MergeIn(BaseModel):
    primary_id:str
    duplicate_id:str
    primary_version:int
    duplicate_version:int
    confirmed_same_person:bool=False
@router.post('/merge')
async def merge(event_id:str,body:MergeIn,db=Depends(get_db),actor=Depends(require_event_member)):
    from .junior_team import context,selected
    event,cfg,_,_=await context(event_id,actor,db,admin=True)
    if not body.confirmed_same_person or body.primary_id==body.duplicate_id:raise HTTPException(400,'Confirm that these two profiles are the same person')
    people=await selected(db,event,[body.primary_id,body.duplicate_id]);(primary,pu),(duplicate,du)=people
    if any(u.id not in (cfg.staff or {}) for eu,u in people):raise HTTPException(409,'Choose two active Junior Platform profiles')
    if duplicate.event_role=='manager' or du.is_platform_superadmin or await db.scalar(select(Membership.id).where(Membership.org_id==event.org_id,Membership.user_id==du.id,Membership.role.in_(['owner','admin']))):raise HTTPException(409,'An inherited event or organisation administrator cannot be retired here')
    a=await db.get(Profile,primary.id);b=await db.get(Profile,duplicate.id)
    if body.primary_version!=(a.version if a else 0) or body.duplicate_version!=(b.version if b else 0):raise HTTPException(409,'Staff details changed. Refresh before merging')
    if await db.scalar(select(Shift.id).where(Shift.event_id==event_id,Shift.event_user_id==duplicate.id)) or await db.scalar(select(Handover.id).where(Handover.event_id==event_id,(Handover.from_user_id==du.id)|(Handover.to_user_id==du.id))):raise HTTPException(409,'This profile has shift or handover history. Transfer its unstarted assignments and ask an administrator to reconcile its history before retiring it.')
    if a and b:a.classrooms=list(dict.fromkeys([*(a.classrooms or []),*(b.classrooms or [])]));a.version+=1
    cfg.staff={uid:value for uid,value in (cfg.staff or {}).items() if uid!=du.id}
    if b:await db.delete(b)
    for m in (await db.scalars(select(Message).where(Message.event_id==event_id,Message.event_user_id==duplicate.id,Message.status.in_(['queued','paused'])))).all():m.status='cancelled';m.error='Duplicate JP profile retired by administrator'
    db.add(JuniorAudit(event_id=event_id,actor_id=actor.id,action='duplicate_jp_staff_merged',detail={'primary_id':primary.id,'retired_id':duplicate.id,'confirmed_same_person':True}))
    await db.commit();return {'merged':True,'primary_id':primary.id,'messages_sent':0}
