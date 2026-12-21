"""Opt-in Juniors access scope. Legacy grants remain event-wide.

Unsupported event-wide tools fail closed for assigned-classroom principals.
This dependency is attached to the parent Juniors router and every child router.
"""
import re
from fastapi import Depends,HTTPException,Request
from sqlalchemy import select
from ..auth import get_current_user,_org_role
from ..database import get_db
from ..models import Event,EventUser
from ..junior_models import JuniorConfig,JuniorChild,JuniorVolunteerProfile,JuniorVolunteerShift,JuniorVolunteerHandover

def visible(child,db):
    rooms=db.info.get('junior_allowed_rooms')
    return rooms is None or child.classroom in rooms

def filter_children(children,db):return [c for c in children if visible(c,db)]

async def enforce(event_id:str,request:Request,db=Depends(get_db),actor=Depends(get_current_user)):
    event=await db.get(Event,event_id)
    if not event:return
    eu=await db.scalar(select(EventUser).where(EventUser.event_id==event_id,EventUser.user_id==actor.id))
    inherited=actor.is_platform_superadmin or await _org_role(actor,event.org_id,db) in ('owner','admin') or bool(eu and eu.event_role=='manager' and not eu.guest_service_scoped)
    if inherited:return
    cfg=await db.get(JuniorConfig,event_id);grant=(cfg.staff or {}).get(actor.id) if cfg and eu else None
    if not isinstance(grant,dict):return
    if grant.get('read_only') and request.method not in ('GET','HEAD','OPTIONS'):
        raise HTTPException(403,'Your Juniors access is read-only')
    if grant.get('scope')!='assigned':return
    profile=await db.get(JuniorVolunteerProfile,eu.id)
    rooms=set(profile.classrooms or []) if profile else set()
    db.info['junior_allowed_rooms']=rooms
    tail=request.url.path.split('/junior',1)[-1].rstrip('/') or '/'
    read=request.method in ('GET','HEAD','OPTIONS')
    if read and tail in ('/config','/children','/programme'):return
    if tail=='/resolve' and request.method=='POST':return  # child_for / resolve result enforce scope
    match=re.fullmatch(r'/children/([^/]+)(?:/.*)?',tail)
    if match:
        child=await db.get(JuniorChild,match.group(1))
        if not child or child.event_id!=event_id or not visible(child,db):raise HTTPException(404,'Child not found in your assigned classrooms')
        if request.method in ('POST','PUT','PATCH'):
            body=await request.json()
            target=body.get('classroom') if isinstance(body,dict) else None
            if target and target not in rooms:raise HTTPException(403,'Choose one of your assigned classrooms')
        return
    # Relief remains limited to assigned rooms; handlers also check ownership.
    if request.method=='POST' and tail=='/team/relief':
        body=await request.json()
        shift=await db.get(JuniorVolunteerShift,body.get('outgoing_shift_id')) if isinstance(body,dict) else None
        if not shift or shift.event_id!=event_id or shift.event_user_id!=eu.id or (shift.plan or {}).get('classroom') not in rooms:
            raise HTTPException(404,'Shift not found in your classrooms')
        return
    relief_match=re.fullmatch(r'/team/relief/([^/]+)/(arrive|return|cancel)',tail)
    if request.method=='POST' and relief_match:
        from . import junior_schedule
        await junior_schedule.load_state(event,db)
        relief=next((r for r in junior_schedule.state(event).get('reliefs',[]) if r['id']==relief_match.group(1)),None)
        if not relief or relief.get('classroom') not in rooms:
            raise HTTPException(404,'Relief request not found in your classrooms')
        return
    # Own shifts and handovers remain available only for assigned rooms.
    if tail=='/team/mine' or re.fullmatch(r'/team/shifts/[^/]+/(?:checkin|checkout)',tail) or tail.startswith('/team/handovers'):
        duties=(await db.scalars(select(JuniorVolunteerShift).where(JuniorVolunteerShift.event_id==event_id,JuniorVolunteerShift.event_user_id==eu.id,JuniorVolunteerShift.enabled.is_(True)))).all()
        if any((d.plan or {}).get('classroom') not in rooms for d in duties):raise HTTPException(403,'A shift is outside your assigned classrooms. Ask your lead to review its assignment.')
        shift_match=re.fullmatch(r'/team/shifts/([^/]+)/(?:checkin|checkout)',tail)
        if shift_match:
            target_shift=await db.get(JuniorVolunteerShift,shift_match.group(1))
            if not target_shift or target_shift.event_id!=event_id or (target_shift.plan or {}).get('classroom') not in rooms:raise HTTPException(404,'Shift not found in your classrooms')
        if request.method=='POST' and tail=='/team/handovers':
            body=await request.json()
            if not isinstance(body,dict):raise HTTPException(422,'Provide handover details')
            for key in ('from_shift_id','to_shift_id'):
                duty=await db.get(JuniorVolunteerShift,body.get(key))
                if not duty or duty.event_id!=event_id or (duty.plan or {}).get('classroom') not in rooms:raise HTTPException(403,'Handover is outside your assigned classrooms')
        elif tail.startswith('/team/handovers/'):
            hand=await db.get(JuniorVolunteerHandover,tail.split('/')[3])
            if not hand or hand.event_id!=event_id or hand.classroom not in rooms:raise HTTPException(404,'Handover not found in your classrooms')
        return
    raise HTTPException(403,'This tool requires all-classroom access. Your current access is limited to assigned classrooms.')
