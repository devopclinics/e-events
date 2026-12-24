"""One explicitly requested test delivery; no bulk recipients or valid child badges."""
from datetime import datetime,timedelta
from sqlalchemy import select,func
from fastapi import HTTPException
from ..junior_models import JuniorMessageDelivery as Delivery,JuniorAudit
from . import junior_team as team,junior_broadcasts as broadcasts
from .junior_practice import is_practice
from services.email_service import send_simple_email

from .junior_guardian_badges import sms_body

SAMPLE_TEXT='TEST ONLY — '+sms_body(['Sample child: [sample QR link — not valid]','Sample sibling: [sample QR link — not valid]'])

def preview(event,actor,person=None):
 from .junior_guardian_badges import sample
 from .junior_schedule_email import html
 from .junior_notification_policy import guardian_sms_footer
 from services.messaging import _brand_sms
 content=html(person,event) if person else sample(event)[0]
 return {'html':content,'sms':_brand_sms(SAMPLE_TEXT,include_footer=guardian_sms_footer(event)),
         'test_email':actor.email,'sample_only':person is None}

async def queue(db,event,actor,body,*,person=None):
 key,fingerprint,previous=await team.prior(db,event,actor,'jp_message_sample',body)
 if previous:return previous
 if await broadcasts.event_communications_blocked(event,db):raise HTTPException(409,'Event communications are blocked')
 kind='schedule' if person else 'badges';channel=getattr(body,'channel','email')
 if kind=='badges' and not (event.setup_preferences or {}).get('junior_guardian_badges_enabled',True):raise HTTPException(409,'QR badge sharing is disabled in JP Settings')
 number=broadcasts.phone(getattr(body,'test_phone',None))
 if channel=='sms' and (not number or not body.phone_confirmed):raise HTTPException(400,'Enter your international mobile number and confirm it belongs to you')
 count=await db.scalar(select(func.count()).select_from(Delivery).where(Delivery.event_id==event.id,Delivery.actor_id==actor.id,Delivery.context['kind'].as_string()=='jp_sample',Delivery.created_at>datetime.utcnow()-timedelta(hours=1)))
 if count>=10:raise HTTPException(429,'Ten samples have been requested in the last hour. Please wait before sending another.')
 target={'id':'sample:'+actor.id,'name':actor.name or 'Test recipient','email':actor.email,'phone':number,'verified':True,'notify':True,'sms':bool(channel=='sms' and body.phone_confirmed),'whatsapp':False,'children':[]}
 reason=await broadcasts.blocker(event,target,channel,db)
 if reason:raise HTTPException(409,reason)
 subject=('TEST ONLY · '+('Staff schedule' if person else 'Children’s QR badges')+' · '+event.name).replace('\r',' ').replace('\n',' ')[:160]
 row=Delivery(event_id=event.id,operation_id=key,audience='volunteer' if person else 'parent_badges',channel=channel,
  recipient=actor.email if channel=='email' else number,recipient_name=target['name'],subject=subject,body=SAMPLE_TEXT if channel=='sms' else 'Requested sample only; no family or staff batch.',
  context={'kind':'jp_sample','sample_type':kind,'sample_person':person,'target_ids':[target['id']],'uploaded_target':target},actor_id=actor.id,status='paused' if is_practice(event) else 'queued')
 db.add(row);await db.flush()
 result={'operation_id':key,'delivery_id':row.id,'recipient':row.recipient,'status':row.status,'sample_only':True}
 team.finish(db,event,actor,'jp_message_sample',key,fingerprint,result);await db.commit();return result

def target(row,event,actor):
 value=row.context['uploaded_target']
 if value['id']!='sample:'+actor.id:raise HTTPException(409,'Sample requester changed')
 if row.channel=='email' and row.recipient.lower()!=(actor.email or '').lower():raise HTTPException(409,'Test email must match the requesting account')
 if row.context['sample_type']=='badges' and not (event.setup_preferences or {}).get('junior_guardian_badges_enabled',True):raise HTTPException(409,'QR badge sharing is disabled')
 return {value['id']:value}

async def transport(row):
 from ..database import AsyncSessionLocal
 from ..models import Event
 async with AsyncSessionLocal() as db:event=await db.get(Event,row.event_id)
 if row.channel=='sms':
  from services import messaging
  from .junior_notification_policy import guardian_sms_footer
  token=messaging._event_context.set(event.id)
  try:result=await messaging.send_custom_sms(phone=row.recipient,body=SAMPLE_TEXT,include_footer=guardian_sms_footer(event))
  finally:messaging._event_context.reset(token)
  result=result if isinstance(result,dict) else {}
  return {'accepted':bool(result.get('provider_message_id')) and str(result.get('status','')).lower() not in ('failed','undelivered','error','rejected'),'provider_id':result.get('provider_message_id'),'provider':result.get('provider')}
 from .junior_guardian_badges import sample
 from .junior_schedule_email import html
 person=row.context.get('sample_person');inline=[];attachments=[]
 if person:content=html(person,event)
 else:
  import re
  content,attachments=sample(event)
  for index,(filename,data,mime) in enumerate(attachments,1):
   cid='sample-ward-'+str(index);content=re.sub(r'data:image/png;base64,[A-Za-z0-9+/=]+','cid:'+cid,content,count=1);inline.append((filename,data,cid))
 content=content.replace('<div style="display:none;', '<div style="padding:12px;background:#fff0ce;color:#704800;font:14px Arial">TEST COPY · Sent only to the requesting operator.</div><div style="display:none;',1) if person else content.replace('<h2 ', '<p>TEST COPY · Sample child only. No valid badge.</p><h2 ',1)
 return {'accepted':bool(await send_simple_email(row.recipient,row.subject,content,event_id=row.event_id,message_kind='jp-broadcast:'+row.id,inline_images=inline,attachments=attachments))}

async def status(db,event,actor,operation_id):
 audit=await db.get(JuniorAudit,operation_id)
 if not audit or audit.event_id!=event.id or audit.actor_id!=actor.id or audit.action!='jp_message_sample':raise HTTPException(404,'Sample not found')
 row=await db.scalar(select(Delivery).where(Delivery.event_id==event.id,Delivery.operation_id==operation_id,Delivery.actor_id==actor.id))
 if not row:raise HTTPException(404,'Sample not found')
 return {'status':row.status,'error':row.error,'recipient':row.recipient}
