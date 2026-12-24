from fastapi import APIRouter,Depends,HTTPException
from pydantic import BaseModel,Field
from typing import Literal
from sqlalchemy import select
from ..auth import require_event_member
from ..database import get_db
from ..junior_models import JuniorAudit,JuniorMessageDelivery as Delivery
from ..services import junior_guardian_badges as service,junior_broadcasts as broadcasts,junior_team as team
from ..services.junior_practice import is_practice
router=APIRouter(prefix='/badges/email')
class Preview(BaseModel):
 channel:Literal['email','sms']='email'
 guardian_ids:list[str]|None=Field(default=None,max_length=1000)
class Send(Preview):
 request_id:str=Field(min_length=8,max_length=80)
 preview_token:str=Field(min_length=64,max_length=64)
 confirmed:bool=False
 acknowledge_skips:bool=False
async def access(event_id,actor,db,write=False):return await broadcasts.access(event_id,actor,db,'parent_badges',write=write)
async def plan(event,ids,db,channel="email"):
 if await broadcasts.event_communications_blocked(event,db):raise HTTPException(409,'Event communications are blocked')
 people,skips=await service.audience(event,db,channel)
 if ids is not None:
  if not ids:raise HTTPException(400,'Choose at least one ready guardian')
  if set(ids)-set(people):raise HTTPException(409,'Guardian links changed. Preview all recipients again.')
  people={k:v for k,v in people.items() if k in ids}
 deliveries=[]
 for person in people.values():
  reason=await broadcasts.blocker(event,person,channel,db)
  if reason:skips.append({'name':person['name'],'child':', '.join(person['children']),'reason':reason});continue
  deliveries.append({'guardian_id':person['id'],'name':person['name'],'email':person['email'],'phone':person['phone'],'children':person['children'],'proof':person['proof']})
 deliveries.sort(key=lambda p:p['guardian_id']);value={'event_name':event.name,'channel':channel,'deliveries':deliveries,'skipped':skips};return value,service.digest(value)
def public(value,token):return {**value,'usage_notice':service.USAGE_NOTICE,'regular_platform_notice':service.REGULAR_PLATFORM_NOTICE,'deliveries':[{**{k:v for k,v in p.items() if k!='proof'},'sms_preview':service.sms_body([name+': [private child link]' for name in p['children']])} for p in value['deliveries']],'preview_token':token,'guardian_count':len(value['deliveries']),'badge_count':sum(len(p['children']) for p in value['deliveries'])}
@router.post('/preview')
async def preview(event_id:str,body:Preview,db=Depends(get_db),actor=Depends(require_event_member)):
 event,*_=await access(event_id,actor,db);value,token=await plan(event,body.guardian_ids,db,body.channel);return public(value,token)
@router.post('/send')
async def send(event_id:str,body:Send,db=Depends(get_db),actor=Depends(require_event_member)):
 event,*_=await access(event_id,actor,db,True);key,fingerprint,previous=await team.prior(db,event,actor,'guardian_qr_email',body)
 if previous:return previous
 if not body.confirmed:raise HTTPException(400,'Review guardian and child links before confirming')
 value,token=await plan(event,body.guardian_ids,db,body.channel)
 if token!=body.preview_token:raise HTTPException(409,'Guardian links or badges changed. Preview again.')
 if value['skipped'] and not body.acknowledge_skips:raise HTTPException(409,'Review and acknowledge skipped recipients')
 if not value['deliveries']:raise HTTPException(409,'No guardian '+body.channel+' recipients are ready')
 rows=[]
 for p in value['deliveries']:
  row=Delivery(event_id=event.id,operation_id=key,audience='parent_badges',channel=body.channel,recipient=p['email'] if body.channel=='email' else p['phone'],recipient_name=p['name'],subject=('Junior Platform check-in ONLY · Children’s QR badges · '+event.name).replace('\r',' ').replace('\n',' ')[:160],body=service.USAGE_NOTICE+'. '+service.REGULAR_PLATFORM_NOTICE+' Your children’s QR badges: '+', '.join(p['children'])+'. Pickup checks remain required.',context={'target_ids':[p['guardian_id']],'kind':'guardian_badges','badge_proof':p['proof']},actor_id=actor.id,status='paused' if is_practice(event) else 'queued');db.add(row);rows.append(row)
 await db.flush();result={'operation_id':key,'delivery_count':len(rows),'delivery_ids':[r.id for r in rows],'status':'paused' if is_practice(event) else 'queued'};team.finish(db,event,actor,'guardian_qr_email',key,fingerprint,result);await db.commit();return result
@router.get('/status/{operation_id}')
async def status(event_id:str,operation_id:str,db=Depends(get_db),actor=Depends(require_event_member)):
 await access(event_id,actor,db);audit=await db.get(JuniorAudit,operation_id)
 if not audit or audit.event_id!=event_id or audit.action!='guardian_qr_email':raise HTTPException(404,'QR email batch not found')
 rows=(await db.scalars(select(Delivery).where(Delivery.event_id==event_id,Delivery.operation_id==operation_id,Delivery.audience=='parent_badges'))).all();return {'deliveries':[{'name':r.recipient_name,'status':r.status,'error':r.error} for r in rows]}

class SamplePreview(BaseModel):
 pass
class SampleSend(BaseModel):
 request_id:str=Field(min_length=8,max_length=80)
 channel:Literal['email','sms']='email'
 test_phone:str|None=Field(default=None,max_length=30)
 phone_confirmed:bool=False
@router.post('/render')
async def render_sample(event_id:str,body:SamplePreview,db=Depends(get_db),actor=Depends(require_event_member)):
 from ..services import junior_message_samples as samples
 event,*_=await access(event_id,actor,db)
 return samples.preview(event,actor)
@router.post('/test')
async def send_sample(event_id:str,body:SampleSend,db=Depends(get_db),actor=Depends(require_event_member)):
 from ..services import junior_message_samples as samples
 event,*_=await access(event_id,actor,db,True)
 return await samples.queue(db,event,actor,body)
@router.get('/sample-status/{operation_id}')
async def sample_status(event_id:str,operation_id:str,db=Depends(get_db),actor=Depends(require_event_member)):
 from ..services import junior_message_samples as samples
 event,*_=await access(event_id,actor,db)
 return await samples.status(db,event,actor,operation_id)
