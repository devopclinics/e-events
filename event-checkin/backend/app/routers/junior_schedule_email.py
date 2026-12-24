import json
from fastapi import APIRouter,Depends,HTTPException
from pydantic import BaseModel,Field
from sqlalchemy import select
from ..auth import require_event_member
from ..database import get_db
from ..models import EventUser,User
from ..junior_models import JuniorVolunteerMessage as Message
from ..services import junior_schedule_email as service,junior_team as team
from .junior_schedule import context
router=APIRouter()
class Scope(BaseModel):
 event_user_ids:list[str]|None=Field(default=None,max_length=500)
class Send(Scope):
 request_id:str=Field(min_length=8,max_length=80)
 fingerprint:str=Field(min_length=64,max_length=64)
async def scoped(db,event,ids):
 if ids is not None:
  if not ids:raise HTTPException(400,'Choose a person with live shifts')
  found=set((await db.scalars(select(EventUser.id).where(EventUser.event_id==event.id,EventUser.id.in_(ids)))).all())
  if found!=set(ids):raise HTTPException(404,'Team member not found in this event')
 return await service.snapshot(db,event,set(ids) if ids is not None else None)
@router.post('/email/preview')
async def preview(event_id:str,body:Scope,db=Depends(get_db),actor=Depends(require_event_member)):
 event,*_=await context(event_id,actor,db,write=False)
 return await scoped(db,event,body.event_user_ids)
@router.post('/email/send')
async def send(event_id:str,body:Send,db=Depends(get_db),actor=Depends(require_event_member)):
 event,*_=await context(event_id,actor,db)
 key,fingerprint,previous=await team.prior(db,event,actor,'schedule_email',body)
 if previous:return previous
 preview=await scoped(db,event,body.event_user_ids)
 if preview['fingerprint']!=body.fingerprint:raise HTTPException(409,'The schedule or recipients changed. Preview again before sending.')
 if not preview['recipients']:raise HTTPException(400,'No people have live shifts to email')
 result={'messages':[]}
 for person in preview['recipients']:
  eu=await db.get(EventUser,person['event_user_id']);user=await db.get(User,eu.user_id)
  msg=await team.queue(db,event,eu,user,'schedule',key+':'+eu.id,actor,body=json.dumps(person),subject=('Your '+event.name+' shifts').replace('\r',' ').replace('\n',' ')[:160]);result['messages'].append({'id':msg.id,'name':person['name'],'status':msg.status})
 team.finish(db,event,actor,'schedule_email',key,fingerprint,result);await db.commit();return result
@router.get('/email/status')
async def status(event_id:str,request_id:str,db=Depends(get_db),actor=Depends(require_event_member)):
 from ..junior_models import JuniorAudit
 event,*_=await context(event_id,actor,db,write=False)
 audit=await db.get(JuniorAudit,team.operation_id(event_id,'schedule_email',request_id))
 if not audit or audit.event_id!=event_id:raise HTTPException(404,'Schedule email batch not found')
 ids=[x['id'] for x in audit.detail['result']['messages']]
 rows=(await db.scalars(select(Message).where(Message.event_id==event_id,Message.id.in_(ids)))).all()
 return {'messages':[{'id':m.id,'status':m.status,'error':m.error} for m in rows]}

class Render(BaseModel):
 event_user_id:str=Field(min_length=1,max_length=36)
class Test(Render):
 request_id:str=Field(min_length=8,max_length=80)
 fingerprint:str=Field(min_length=64,max_length=64)
@router.post('/email/render')
async def render(event_id:str,body:Render,db=Depends(get_db),actor=Depends(require_event_member)):
 from ..services import junior_message_samples as samples
 event,*_=await context(event_id,actor,db,write=False)
 value=await scoped(db,event,[body.event_user_id])
 if not value['recipients']:raise HTTPException(409,'This person has no published shifts')
 return {**samples.preview(event,actor,value['recipients'][0]),'fingerprint':value['fingerprint']}
@router.post('/email/test')
async def test_email(event_id:str,body:Test,db=Depends(get_db),actor=Depends(require_event_member)):
 from ..services import junior_message_samples as samples
 event,*_=await context(event_id,actor,db)
 value=await scoped(db,event,[body.event_user_id])
 if value['fingerprint']!=body.fingerprint or not value['recipients']:raise HTTPException(409,'Schedule changed. Refresh the preview first.')
 return await samples.queue(db,event,actor,body,person=value['recipients'][0])
@router.get('/email/sample-status/{operation_id}')
async def sample_status(event_id:str,operation_id:str,db=Depends(get_db),actor=Depends(require_event_member)):
 from ..services import junior_message_samples as samples
 event,*_=await context(event_id,actor,db,write=False)
 return await samples.status(db,event,actor,operation_id)
