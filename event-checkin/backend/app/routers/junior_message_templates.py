"""Event-local reusable staff messages. Saving a template never queues delivery."""
import re
from typing import Literal
from uuid import UUID
from fastapi import APIRouter,Depends,HTTPException
from pydantic import BaseModel,Field,field_validator
from ..auth import require_event_member
from ..database import get_db
from ..services.junior_permissions import can
from ..services.junior_attention import DEFAULT_MESSAGE
from ..junior_models import JuniorAudit

router=APIRouter(prefix='/message-templates')
DEFAULTS=[
 {'id':'parent-attention','audience':'parent','title':'Parent / guardian attention','subject':'Please come to the Junior Platform','body':DEFAULT_MESSAGE},
 {'id':'parent-pickup','audience':'parent','title':'Please collect your child','subject':'Junior Platform pickup','body':'Asalamu alaykum. Please make your way to the Junior Platform to collect {{child_name}}. Our team will complete the usual verified pickup with you. Thank you!'},
 {'id':'rotation','audience':'volunteer','title':'Resume your rotation','subject':'Please resume your Junior Platform rotation','body':'Asalamu alaykum. Please report to {{station}} at {{time}} to resume your Junior Platform rotation for {{event_name}}. Thank you!'},
 {'id':'station','audience':'volunteer','title':'Report to your station','subject':'Please report to your Junior Platform station','body':'Asalamu alaykum. Please report to {{station}} at {{time}} and check in with the Junior Platform lead. Thank you!'},
 {'id':'handover','audience':'volunteer','title':'Prepare for handover','subject':'Junior Platform handover','body':'Asalamu alaykum. Please meet the incoming team at {{station}} at {{time}}. Count the children together and complete the handover before leaving. Thank you!'},
 {'id':'cover','audience':'volunteer','title':'Volunteer cover needed','subject':'Junior Platform cover requested','body':'Asalamu alaykum. We need volunteer cover at {{station}} at {{time}}. Please contact the Junior Platform lead to confirm your availability. Thank you!'},
]

class TemplateIn(BaseModel):
 id:str
 audience:Literal['parent','volunteer']
 title:str=Field(min_length=1,max_length=80)
 subject:str=Field(min_length=1,max_length=160)
 body:str=Field(min_length=1,max_length=1500)
 @field_validator('id')
 @classmethod
 def uuid_id(cls,value):
  return str(UUID(value))
 @field_validator('title','subject','body')
 @classmethod
 def required(cls,value):
  value=value.strip()
  if not value:raise ValueError('Message fields cannot be blank')
  return value
 @field_validator('subject','title')
 @classmethod
 def one_line(cls,value):
  if '\n' in value or '\r' in value:raise ValueError('Use one line for the title and subject')
  return value
 @field_validator('body')
 @classmethod
 def variables(cls,value):
  keys=set(re.findall(r'{{\s*(\w+)\s*}}',value))
  if keys-{'event_name','child_name','parent_name','volunteer_name','station','time'}:raise ValueError('Use only event_name, child_name, parent_name, volunteer_name, station and time placeholders')
  if '{{' in re.sub(r'{{\s*(\w+)\s*}}','',value) or '}}' in re.sub(r'{{\s*(\w+)\s*}}','',value):raise ValueError('Check the message placeholders')
  return value

async def context(event_id,actor,db,write=False):
 from .junior import access
 event,cfg,role,admin=await access(event_id,actor,db,write=write)
 if not any(can(role,p) for p in ('attention','messages','volunteers')):raise HTTPException(403,'Messaging permission required')
 if write and not admin:raise HTTPException(403,'Only a Juniors Admin can save reusable messages')
 return event,cfg,role,admin

@router.get('')
async def templates(event_id:str,db=Depends(get_db),actor=Depends(require_event_member)):
 event,cfg,role,admin=await context(event_id,actor,db)
 allowed={'parent'} if can(role,'attention') or can(role,'messages') else set()
 if can(role,'volunteers'):allowed.add('volunteer')
 custom=cfg.message_templates if cfg else []
 return {'templates':[{**t,'editable':False} for t in DEFAULTS if t['audience'] in allowed]+[{**t,'editable':admin} for t in custom if t['audience'] in allowed],
         'can_save':admin,'audiences':sorted(allowed)}

@router.post('',status_code=201)
async def save(event_id:str,body:TemplateIn,db=Depends(get_db),actor=Depends(require_event_member)):
 event,cfg,_,_=await context(event_id,actor,db,write=True)
 if body.audience=='volunteer' and 'child_name' in re.findall(r'{{\s*(\w+)\s*}}',body.body):raise HTTPException(400,'Child placeholders are only for parent messages')
 if not cfg:raise HTTPException(409,'Complete Juniors setup before saving reusable messages')
 rows=list(cfg.message_templates or []);value=body.model_dump()
 existing=next((t for t in rows if t['id']==body.id),None)
 if existing:
  if existing!=value:raise HTTPException(409,'This save belongs to another message. Save a new copy.')
  return existing
 if len(rows)>=50:raise HTTPException(409,'This event has reached its 50 saved-message limit')
 cfg.message_templates=[*rows,value]
 db.add(JuniorAudit(event_id=event.id,actor_id=actor.id,action='message_template_saved',detail={'template_id':body.id,'audience':body.audience,'title':body.title}))
 await db.commit()
 return value
