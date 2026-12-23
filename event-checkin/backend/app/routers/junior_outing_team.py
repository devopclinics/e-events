from fastapi import APIRouter,Depends,HTTPException
from pydantic import BaseModel,Field
from sqlalchemy import select
from ..auth import require_event_member
from ..database import get_db
from ..junior_models import JuniorOuting,JuniorOutingMember,JuniorVolunteerShift as Shift,JuniorAudit
from ..services import junior_outing_team as service,junior_schedule as schedule
router=APIRouter(prefix='/outings')
class TeamIn(BaseModel):
    version:int=Field(ge=0)
    shift_ids:list[str]=Field(max_length=20)
    source_label:str=Field(default='',max_length=120)
    handover_note:str=Field(default='',max_length=500)
    handover_classrooms:dict[str,str]=Field(default_factory=dict,max_length=20)

async def context(event_id,outing_id,db,actor,write=False):
    from .junior import access
    event,cfg,role,admin=await access(event_id,actor,db,permission='outings',write=write)
    outing=await db.get(JuniorOuting,outing_id)
    if not outing or outing.event_id!=event_id:raise HTTPException(404,'Outing not found in this event')
    await schedule.load_state(event,db)
    return event,outing,cfg

@router.get('/{outing_id}/team/options')
async def options(event_id:str,outing_id:str,db=Depends(get_db),actor=Depends(require_event_member)):
    event,outing,cfg=await context(event_id,outing_id,db,actor)
    shifts=(await db.scalars(select(Shift).where(Shift.event_id==event_id,Shift.enabled.is_(True)))).all()
    identities=[s.id for s in shifts if service.planned_for(s,outing,event)]
    return {'version':schedule.state(event).get('outing_teams',{}).get(outing.id,{}).get('version',0),'members':await service.members(event,outing,db,identities)}

@router.put('/{outing_id}/team')
async def assign(event_id:str,outing_id:str,body:TeamIn,db=Depends(get_db),actor=Depends(require_event_member)):
    event,outing,cfg=await context(event_id,outing_id,db,actor,True);data=schedule.state(event);old=data.get('outing_teams',{}).get(outing.id,{})
    if old.get('version',0)!=body.version:raise HTTPException(409,'The outing team changed. Refresh before saving.')
    if outing.closed:raise HTTPException(409,'This outing is closed')
    if await db.scalar(select(JuniorOutingMember.child_id).where(JuniorOutingMember.outing_id==outing.id,JuniorOutingMember.departed_at.is_not(None)).limit(1)):raise HTTPException(409,'The outing has departures recorded. Keep its team history and ask the supervisor to reconcile it.')
    if len(set(body.shift_ids))!=len(body.shift_ids):raise HTTPException(400,'Select each assignment once')
    people=await service.members(event,outing,db,body.shift_ids)
    if any(not p['valid'] or p.get('checked_out_at') for p in people):raise HTTPException(409,'Choose active outing shifts on the scheduled day; finished or classroom shifts cannot be linked')
    if len({p['event_user_id'] for p in people})!=len(people):raise HTTPException(400,'Select one outing shift per staff member')
    if set(body.handover_classrooms)-set(body.shift_ids) or any(room not in (cfg.classrooms or []) for room in body.handover_classrooms.values()):raise HTTPException(400,'Use selected shifts and configured classrooms for return handover')
    record={'version':body.version+1,'shift_ids':body.shift_ids,'source_label':body.source_label.strip(),'handover_note':body.handover_note.strip(),'handover_classrooms':body.handover_classrooms}
    schedule.store(event,{**data,'outing_teams':{**data.get('outing_teams',{}),outing.id:record}})
    db.add(JuniorAudit(event_id=event_id,actor_id=actor.id,action='outing_team_assigned',detail={'outing_id':outing.id,**record}));await db.commit()
    return await service.summary(event,outing,db)
