from typing import Literal
from datetime import datetime
from fastapi import APIRouter,Depends,HTTPException,Query
from pydantic import BaseModel,Field,field_validator
from sqlalchemy import select
from ..auth import require_event_member
from ..database import get_db
from ..models import WhatsAppTemplateSubmission
from ..junior_models import JuniorMessageDelivery as Delivery,JuniorVolunteerProfile,JuniorAudit
from ..services import junior_broadcasts as service,junior_team
from ..services.junior_history import page
from ..services.junior_practice import is_practice
router=APIRouter(prefix='/broadcasts')
Audience=Literal['parent','volunteer','uploaded']
Channel=Literal['email','sms','whatsapp']
class Draft(BaseModel):
 audience:Audience
 recipient_text:str=Field(default="",max_length=100000)
 phone_permission_confirmed:bool=False
 child_id:str|None=Field(default=None,min_length=1,max_length=36)
 scope:Literal['selected','all']='selected'
 recipient_ids:list[str]=Field(default_factory=list,max_length=1000)
 channels:list[Channel]=Field(min_length=1,max_length=3)
 subject:str=Field(min_length=1,max_length=160)
 body:str=Field(min_length=1,max_length=1500)
 whatsapp_template_ref:str|None=Field(default=None,max_length=180)
 whatsapp_values:dict[str,str]=Field(default_factory=dict,max_length=20)
 @field_validator('subject','body')
 @classmethod
 def not_blank(cls,value):
  value=value.strip()
  if not value:raise ValueError('Message fields cannot be blank')
  return value
 @field_validator('subject')
 @classmethod
 def one_line(cls,value):
  if '\r' in value or '\n' in value:raise ValueError('Use one line for the subject')
  return value
 @field_validator('whatsapp_values')
 @classmethod
 def variable_size(cls,values):
  if any(len(k)>80 or len(v)>300 for k,v in values.items()):raise ValueError('Keep WhatsApp variables within 300 characters')
  return values
class Send(Draft):
 request_id:str=Field(min_length=8,max_length=80)
 preview_token:str=Field(min_length=64,max_length=64)
 confirmed:bool=False
 acknowledge_skips:bool=False
class Consent(BaseModel):
 request_id:str=Field(min_length=8,max_length=80)
 phones:dict[str,str]=Field(min_length=1,max_length=1000)
 channels:list[Literal['sms','whatsapp']]=Field(max_length=2)
 confirmed_permission:bool=False

@router.get('/options')
async def options(event_id:str,audience:Audience,db=Depends(get_db),actor=Depends(require_event_member),child_id:str|None=None):
 event,_,_,_=await service.access(event_id,actor,db,audience)
 if await service.event_communications_blocked(event,db):raise HTTPException(409,'Event communications are blocked')
 targets=await service.targets(event,audience,db,child_id=child_id)
 people=[]
 for t in targets.values():
  blockers={c:await service.blocker(event,t,c,db,check_policy=False) for c in ('email','sms','whatsapp')}
  people.append({'id':t['id'],'name':t['name'],'children':sorted(set(t['children'])),'email':t['email'],'phone':t['phone'] if audience=='volunteer' else service.masked(t['phone']),'sms_permission':t['sms'],'whatsapp_permission':t['whatsapp'],'blockers':blockers})
 approved=await service.templates(event,db)
 if audience=='volunteer':approved=[t for t in approved if not(set(t.variables or []) & {'child_name','parent_name'})]
 pending=(await db.scalars(select(WhatsAppTemplateSubmission).where(WhatsAppTemplateSubmission.status.in_(['pending_review','submitting']),
     (WhatsAppTemplateSubmission.org_id==event.org_id)|WhatsAppTemplateSubmission.is_shared.is_(True)))).all()
 pending=[t for t in pending if (t.category or '').upper()=='UTILITY' and not(audience=='volunteer' and set(t.variables or []) & {'child_name','parent_name'})]
 return {'people':people,'practice_mode':is_practice(event),'whatsapp_pending':[{'name':t.name,'status':t.status} for t in pending],
         'whatsapp_templates':[{'name':t.name,'ref':service.ref(t),'body':t.body,'variables':t.variables or []} for t in approved]}

@router.post('/preview')
async def preview(event_id:str,body:Draft,db=Depends(get_db),actor=Depends(require_event_member)):
 event,_,_,_=await service.access(event_id,actor,db,body.audience)
 value,fingerprint=await service.plan(event,body,db)
 result=service.public_plan(value,fingerprint)
 if body.audience=="uploaded":
  from ..entitlements import channel_weight
  result["estimated_credits"]=sum(channel_weight(d["channel"],org_id=event.org_id) for d in value["deliveries"])
 return result

@router.post('/send',status_code=201)
async def send(event_id:str,body:Send,db=Depends(get_db),actor=Depends(require_event_member)):
 event,_,_,_=await service.access(event_id,actor,db,body.audience,write=True)
 identity,fingerprint,previous=await junior_team.prior(db,event,actor,'junior_broadcast',body)
 if previous:return previous
 if not body.confirmed:raise HTTPException(400,'Review recipients, channels and message before confirming')
 value,token=await service.plan(event,body,db)
 if token!=body.preview_token:raise HTTPException(409,'Recipients, consent or sending setup changed. Review a fresh preview.')
 if value['skipped'] and not body.acknowledge_skips:raise HTTPException(409,'Acknowledge the skipped deliveries before sending')
 if not value['deliveries']:raise HTTPException(409,'No deliveries are ready. Resolve the contact or channel issues.')
 queued=[]
 for delivery in value['deliveries']:
  row=Delivery(event_id=event.id,operation_id=identity,audience=body.audience,actor_id=actor.id,**delivery,status='paused' if is_practice(event) else 'queued')
  db.add(row);queued.append(row)
 await db.flush()
 ids=[row.id for row in queued]
 result={'operation_id':identity,'people_count':len(value['target_ids']),'delivery_count':len(ids),'delivery_ids':ids,'skipped_count':len(value['skipped']),'status':'paused' if is_practice(event) else 'queued'}
 junior_team.finish(db,event,actor,'junior_broadcast',identity,fingerprint,result);await db.commit()
 return result

@router.post('/volunteer-permissions')
async def permissions(event_id:str,body:Consent,db=Depends(get_db),actor=Depends(require_event_member)):
 event,_,_,_=await service.access(event_id,actor,db,'volunteer',write=True)
 identity,fingerprint,previous=await junior_team.prior(db,event,actor,'junior_phone_permission',body)
 if previous:return previous
 if not body.confirmed_permission:raise HTTPException(400,'Confirm that permission was obtained from these volunteers')
 targets=await service.targets(event,'volunteer',db)
 for id,number in body.phones.items():
  t=targets.get(id);profile=await db.get(JuniorVolunteerProfile,id)
  if not t or not profile or not t['phone'] or t['phone']!=number:raise HTTPException(409,'A selected volunteer phone changed or is missing. Refresh first.')
  profile.messaging_permissions={'phone':number,'channels':sorted(set(body.channels))}
 result={'updated':len(body.phones)}
 junior_team.finish(db,event,actor,'junior_phone_permission',identity,fingerprint,result);await db.commit()
 return result

@router.get('/history')
async def history(event_id:str,audience:Audience,before_id:str|None=None,limit:int=Query(50,ge=1,le=100),db=Depends(get_db),actor=Depends(require_event_member)):
 await service.access(event_id,actor,db,audience)
 rows,cursor=await page(db,Delivery,[Delivery.event_id==event_id,Delivery.audience==audience],Delivery.created_at,before_id=before_id,limit=limit)
 return {'items':[{'id':r.id,'operation_id':r.operation_id,'channel':r.channel,'recipient':service.masked(r.recipient),'recipient_name':r.recipient_name,'body':r.body,'status':r.status,'error':r.error,'created_at':r.created_at} for r in rows],'next_cursor':cursor}
