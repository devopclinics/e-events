"""Reviewed, deduplicated Junior announcements; independent of custody and shifts."""
import asyncio,hashlib,json,re,logging
from datetime import datetime,timedelta
from html import escape
from sqlalchemy import select,or_
from fastapi import HTTPException
from ..database import AsyncSessionLocal
from ..models import Event,EventUser,User,WhatsAppTemplateSubmission,MessageCreditLedger,EmailDeliveryEvent
from ..junior_models import JuniorChild,JuniorContact,JuniorVolunteerProfile,JuniorMessageDelivery as Delivery
from ..config import settings
from ..entitlements import can_use_paid_channels,reserve_message_credit,last_credit_ledger_id
from .junior_practice import is_practice
from .junior_attention import masked
from .junior_permissions import can
from .public_event_policy import event_communications_blocked
from . import junior_guests as shared,junior_volunteers as volunteers
from services import messaging
from services.email_service import send_simple_email
from services.outbound_safety import recipient_allowed
logger=logging.getLogger(__name__)

async def access(event_id,actor,db,audience,write=False):
 if audience=='parent_badges':
  from ..routers.junior import access as junior_access
  result=await junior_access(event_id,actor,db,write=write,permission='messages')
  if not result[3]:raise HTTPException(403,'Only a Juniors administrator can share child QR badges')
  return result
 if audience in ('phone_list','parent_reminder'):
  if audience=='parent_reminder':
   from ..auth import require_guest_view_access,_org_role
   await require_guest_view_access(event_id=event_id,user=actor,db=db)
   parent_event=await db.get(Event,event_id)
   if not actor.is_platform_superadmin and await _org_role(actor,parent_event.org_id,db) not in ('owner','admin'):
    eu=await db.scalar(select(EventUser).where(EventUser.event_id==event_id,EventUser.user_id==actor.id))
    if eu and eu.feature_permissions is not None and eu.feature_permissions.get('guests') not in ('view','manage'):raise HTTPException(403,'Guest list access is required for parent registration reminders')
  from .phone_list_messaging import access as phone_access
  return await phone_access(event_id,actor,db,write=write)
 from ..routers.junior import access as junior_access
 event,cfg,role,admin=await junior_access(event_id,actor,db,write=write,permission='messages' if audience in ('parent','uploaded') else 'volunteers')
 return event,cfg,role,admin

def phone(value):
 value=re.sub(r'[\s()-]','',value or '')
 return value if re.fullmatch(r'\+[1-9]\d{7,14}',value) else None

async def targets(event,audience,db,child_id=None,badge_channel="email"):
 if audience=='parent_badges':
  from .junior_guardian_badges import audience as badge_audience
  return (await badge_audience(event,db,badge_channel))[0]
 if child_id:
  if audience!='parent':raise HTTPException(400,'A child filter is available only for parent messages')
  child=await db.get(JuniorChild,child_id)
  if not child or child.event_id!=event.id:raise HTTPException(404,'Child not found in this event')
  if not await shared.refresh_child(event,child,db):raise HTTPException(409,'This child is no longer an active junior in this event')
 result={}
 if audience=='parent_reminder':
  from .parent_reminders import audience as parent_audience
  return (await parent_audience(event,db))[0]
 if audience=='uploaded':return result
 if audience=='parent':
  rows=(await db.execute(select(JuniorContact,JuniorChild).join(JuniorChild,JuniorChild.id==JuniorContact.child_id).where(JuniorChild.event_id==event.id,JuniorChild.retired_at.is_(None),*([JuniorChild.id==child_id] if child_id else [])).order_by(JuniorContact.id))).all()
  for contact,child in rows:
   guardian=await shared.refresh_contact(event,child,contact,db)
   if not guardian:continue
   key=guardian.id
   if key not in result:result[key]={'id':key,'name':contact.name,'email':contact.email,'phone':phone(contact.phone),'children':[], 'sms':True,'whatsapp':True,'verified':True,'notify':True}
   t=result[key];t['children'].append(child.name)
   t['sms'] &= bool(contact.sms_consent);t['whatsapp'] &= bool(guardian.whatsapp_consent)
   # Announcement permission is separate from physical collector verification.
   t['notify'] &= bool(contact.notify)
   # Conflicting contacts must be corrected rather than choosing a stale address.
   if (t['email'] or '').lower()!=(contact.email or '').lower():t['email']=None
   if t['phone']!=phone(contact.phone):t['phone']=None
 else:
  rows=(await db.execute(select(EventUser,User,JuniorVolunteerProfile).join(User,User.id==EventUser.user_id).outerjoin(JuniorVolunteerProfile,JuniorVolunteerProfile.event_user_id==EventUser.id).where(EventUser.event_id==event.id).order_by(User.name))).all()
  for eu,user,profile in rows:
   if not await volunteers.team_member(event,type('Duty',(),{'event_user_id':eu.id})(),db):continue
   number=phone(profile.phone) if profile else None
   grant=profile.messaging_permissions or {} if profile else {}
   channels=grant.get('channels',[]) if number and grant.get('phone')==number else []
   result[eu.id]={'id':eu.id,'name':profile.name if profile else user.name,'email':user.email,'phone':number,'children':[],'sms':'sms' in channels,'whatsapp':'whatsapp' in channels,'verified':True,'notify':True}
 if len(result)>1000:raise HTTPException(409,'This audience exceeds 1,000 people. Split it into smaller groups.')
 return result

async def templates(event,db):
 rows=(await db.scalars(select(WhatsAppTemplateSubmission).where(WhatsAppTemplateSubmission.status=='approved',or_(WhatsAppTemplateSubmission.org_id==event.org_id,WhatsAppTemplateSubmission.is_shared.is_(True))))).all()
 return [t for t in rows if (t.category or '').upper()=='UTILITY' and t.bird_project_id and t.bird_channel_template_id]

def ref(template):return template.bird_project_id+':'+template.bird_channel_template_id

async def blocker(event,target,channel,db,providers=True,check_policy=True):
 if target.get('parent_prior_blocker'):return target['parent_prior_blocker']
 if check_policy and await event_communications_blocked(event,db):return 'Event communications are blocked'
 if not target['verified']:return 'Guardian link is not verified'
 if not target['notify']:return 'Guardian updates are not authorized'
 destination=target['email'] if channel=='email' else target['phone']
 if not destination:return 'Email missing or conflicting' if channel=='email' else 'Valid international phone missing or conflicting'
 if channel in (event.blocked_messaging_channels or []):return 'Channel blocked for this event'
 if not recipient_allowed(channel,destination):return 'Recipient blocked by sending policy'
 if channel!='email' and not target[channel]:return channel.upper()+' permission is not recorded for this phone'
 if providers and not is_practice(event):
  if channel!='email' and not can_use_paid_channels(event):return 'Paid messaging is not available'
  if channel=='email':
   if not(settings.resend_api_key or settings.smtp_host or(settings.bird_email_api_base and settings.bird_access_key and settings.bird_workspace_id)):return 'Email setup required'
  elif not messaging._channel_ready(channel,destination):return channel.upper()+' provider setup required'
  if channel=='whatsapp' and messaging._wa_provider()!='bird':return 'Approved templates require the configured Bird channel'
 return None

def render(text,values):
 keys=set(re.findall(r'{{\s*(\w+)\s*}}',text))
 if keys-set(values):raise HTTPException(400,'Fill message variables: '+', '.join(sorted(keys-set(values))))
 rest=re.sub(r'{{\s*(\w+)\s*}}','',text)
 if '{{' in rest or '}}' in rest:raise HTTPException(400,'Check the message placeholders')
 return re.sub(r'{{\s*(\w+)\s*}}',lambda m:str(values[m.group(1)]),text)

async def plan(event,body,db,providers=True):
 if await event_communications_blocked(event,db):raise HTTPException(409,'Event communications are blocked')
 child_id=getattr(body,'child_id',None)
 issues=[];duplicates=0
 if body.audience=='parent_reminder':
  from .parent_reminders import audience as parent_audience
  if body.channels!=['sms'] or child_id:raise HTTPException(400,'Parent registration reminders support SMS only')
  all_targets,issues=await parent_audience(event,db,check_history=True,allow_resend=getattr(body,'allow_resend',False))
 elif body.audience=='phone_list':
  from .phone_lists import parse
  if child_id or 'email' in body.channels:raise HTTPException(400,'Uploaded phone lists support SMS and WhatsApp only')
  if not body.phone_permission_confirmed:raise HTTPException(400,'Confirm permission to message these phone numbers')
  all_targets,issues,duplicates=parse(body.recipient_text)
 else:all_targets=await targets(event,body.audience,db,child_id=child_id)
 ids=sorted(all_targets) if body.scope=='all' or body.audience=='phone_list' else sorted(set(body.recipient_ids))
 if not ids:raise HTTPException(400,'Select at least one recipient')
 if set(ids)-set(all_targets):raise HTTPException(409,'A recipient is no longer in this event audience. Refresh the recipients.')
 approved=None
 if 'whatsapp' in body.channels:
  approved=next((t for t in await templates(event,db) if ref(t)==body.whatsapp_template_ref),None)
  if not approved:raise HTTPException(409,'Choose an approved utility WhatsApp template')
 skipped=[{**issue,'channel':channel} for issue in issues for channel in sorted(set(body.channels))];groups={};blocked=set()
 for channel in sorted(set(body.channels)):
  for id in ids:
   target=all_targets[id];destination=target['email'] if channel=='email' else target['phone']
   normalized=(destination or '').lower() if channel=='email' else destination
   key=(channel,normalized)
   problem=await blocker(event,target,channel,db,providers=providers,check_policy=False)
   if problem:
    skipped.append({'target_id':id,'name':target['name'],'channel':channel,'reason':problem})
    if normalized:blocked.add(key)
    continue
   if key not in groups:groups[key]=[]
   groups[key].append(target)
 deliveries=[]
 for (channel,destination),people in groups.items():
  if (channel,destination) in blocked:
   skipped.extend({'target_id':t['id'],'name':t['name'],'channel':channel,'reason':'A linked recipient at this address is blocked or has not consented'} for t in people);continue
  names=', '.join(sorted(set(p['name'] for p in people)))
  children=', '.join(sorted(set(n for p in people for n in p['children'])))
  context={'event_name':event.name,'child_name':children,'parent_name':names,'volunteer_name':names}
  if body.audience=='volunteer' and 'child_name' in re.findall(r'{{\s*(\w+)\s*}}',body.body):raise HTTPException(400,'Choose volunteer wording without child placeholders')
  params={}
  if channel=='whatsapp':
   for key in approved.variables or []:
    value=body.whatsapp_values.get(key)
    if value is None:value=context.get(key)
    if value is None or not str(value).strip():raise HTTPException(400,'Fill WhatsApp variable: '+key)
    params[key]=render(str(value),context)
    if not params[key].strip() or len(params[key])>300:raise HTTPException(400,'Fill WhatsApp variable within 300 characters: '+key)
   text=render(approved.body,params)
  else:text=render(body.body,context)
  if body.audience=='parent_reminder' and len(messaging._brand_sms(text))>1500:raise HTTPException(422,'A combined parent SMS exceeds 1,500 characters. Shorten the wording or correct shared parent numbers.')
  deliveries.append({'channel':channel,'recipient':destination,'recipient_name':names[:255],'body':text,'subject':body.subject,
    'context':{'target_ids':sorted(p['id'] for p in people),'whatsapp_ref':ref(approved) if channel=='whatsapp' else None,'whatsapp_keys':list(approved.variables or []) if channel=='whatsapp' else [],'whatsapp_params':params}})
  if body.audience=='phone_list':
   deliveries[-1]['context']['uploaded_target']=people[0]
   if not getattr(body,'sms_include_prefix',True):deliveries[-1]['context']['sms_include_prefix']=False
   if not getattr(body,'sms_include_footer',True):deliveries[-1]['context']['sms_include_footer']=False
  if body.audience=='parent_reminder':
   deliveries[-1]['context'].update(parent_snapshot={p['id']:{'children':p['children'],'contact_ids':p['contact_ids'],'name':p['name']} for p in people},parent_resend=getattr(body,'allow_resend',False),parent_history_ids=sorted(set(x for p in people for x in p.get('prior_reminder_ids',[]))),parent_history=[h for p in people for h in p.get('prior_reminders',[])])
  if child_id:deliveries[-1]['context']['child_id']=child_id
 value={'audience':body.audience,'scope':body.scope,'target_ids':ids,'deliveries':deliveries,'skipped':skipped,'channels':sorted(set(body.channels))}
 if body.audience=='phone_list':value['duplicates_removed']=duplicates
 fingerprint=hashlib.sha256(json.dumps(value,sort_keys=True,default=str).encode()).hexdigest()
 return value,fingerprint

def public_plan(value,fingerprint):
 return {'duplicates_removed':value.get('duplicates_removed',0),'preview_token':fingerprint,'audience':value['audience'],'scope':value['scope'],'people_count':len(value['target_ids']),'delivery_count':len(value['deliveries']),'skipped':value['skipped'],
  'deliveries':[{k:v for k,v in row.items() if k not in ('recipient','context')}|{'recipient':masked(row['recipient']),**({'previous_reminders':row['context'].get('parent_history',[])} if value['audience']=='parent_reminder' else {}),**({'body':messaging._brand_sms(row['body'],include_footer=row['context'].get('sms_include_footer',True),include_prefix=row['context'].get('sms_include_prefix',True))} if value['audience'] in ('phone_list','parent_reminder') and row['channel']=='sms' else {})} for row in value['deliveries']]}

async def transport(row):
 if row.context.get('kind')=='jp_sample':
  from .junior_message_samples import transport as sample_transport
  return await sample_transport(row)
 if row.audience=='parent_badges':
  from .junior_guardian_badges import transport as badge_transport
  return await badge_transport(row)
 if row.channel=='email':
  return {'accepted':bool(await send_simple_email(row.recipient,row.subject,'<p>'+escape(row.body).replace('\n','<br>')+'</p>',event_id=row.event_id,message_kind='jp-broadcast:'+row.id))}
 token=messaging._event_context.set(row.event_id)
 try:
  if row.channel=='sms':result=await messaging.send_custom_sms(phone=row.recipient,body=row.body,**({'include_footer':row.context.get('sms_include_footer',True),'include_prefix':row.context.get('sms_include_prefix',True)} if row.audience=='phone_list' else {}))
  else:result=await messaging.send_custom_template_whatsapp(phone=row.recipient,template_ref=row.context['whatsapp_ref'],params=[row.context['whatsapp_params'][k] for k in row.context['whatsapp_keys']],var_keys=row.context['whatsapp_keys'])
 finally:messaging._event_context.reset(token)
 result=result if isinstance(result,dict) else {}
 return {'accepted':bool(result.get('provider_message_id')) and str(result.get('status','')).lower() not in ('failed','error','rejected','undelivered'),'provider_id':result.get('provider_message_id'),'provider':result.get('provider')}

async def deliver(identity,sessions=None,sender=None):
 sessions=sessions or AsyncSessionLocal;sender=sender or transport
 async with sessions() as db:
  initial=await db.get(Delivery,identity)
  if not initial:return
  event=await db.scalar(select(Event).where(Event.id==initial.event_id).with_for_update())
  row=await db.scalar(select(Delivery).where(Delivery.id==identity).with_for_update(skip_locked=True).execution_options(populate_existing=True))
  if not row or row.status!='queued':return
  reason=None
  if not event or (row.audience not in ('phone_list','parent_reminder') and not event.junior_program_enabled):reason='Juniors is no longer enabled'
  elif is_practice(event):reason='Practice events never send'
  elif row.created_at<datetime.utcnow()-timedelta(hours=1):reason='Announcement expired; review and send a current message'
  actor=await db.get(User,row.actor_id)
  if not reason:
   if not actor or not actor.is_active:reason='Requesting staff account is inactive'
   else:
    try:await access(event.id,actor,db,row.audience,write=True)
    except HTTPException:reason='Messaging permission changed'
  if not reason:
   try:
    if row.context.get('kind')=='jp_sample':
     from .junior_message_samples import target as sample_target
     current=sample_target(row,event,actor)
    else:current={row.context['uploaded_target']['id']:row.context['uploaded_target']} if row.audience=='phone_list' else await targets(event,row.audience,db,child_id=row.context.get('child_id'),badge_channel=row.channel)
   except HTTPException:current={}
   for id in row.context['target_ids']:
    target=current.get(id)
    if not target:reason='Recipient is no longer in this audience';break
    if row.audience=='parent_reminder' and row.context.get('parent_snapshot',{}).get(id)!={k:target[k] for k in ('children','contact_ids','name')}:reason='Invitee registration or parent permissions changed. Review a fresh message.';break
    if row.audience=='parent_badges' and target.get('proof')!=row.context.get('badge_proof'):reason='Guardian or child badge links changed. Preview a fresh badge message.';break
    address=target['email'] if row.channel=='email' else target['phone']
    if (address or '').lower()!=row.recipient.lower():reason='Recipient contact changed';break
    reason=await blocker(event,target,row.channel,db,providers=sender is transport)
    if reason:break
  if not reason and row.audience=='parent_reminder':
   from .parent_reminders import dispatch_blocker
   reason=await dispatch_blocker(event,row,db)
  if not reason and row.channel=='whatsapp':
   template=next((t for t in await templates(event,db) if ref(t)==row.context['whatsapp_ref']),None)
   if not template or list(template.variables or [])!=row.context['whatsapp_keys'] or render(template.body,row.context['whatsapp_params'])!=row.body:reason='WhatsApp approval or wording changed'
  if reason:
   row.status='paused' if event and is_practice(event) else 'setup_required';row.error=reason;await db.commit();return
  if not await reserve_message_credit(event,row.channel,db=db,reason='junior_announcement',provider_message_id='jp-broadcast:'+row.id):
   row.status='setup_required';row.error='Message credits required';await db.commit();return
  row.ledger_id=last_credit_ledger_id(event);row.status='sending';row.attempted_at=datetime.utcnow();await db.commit()
 try:
  result=await sender(row);status='accepted' if result.get('accepted') else 'review_required'
 except Exception:
  logger.exception('Junior announcement outcome uncertain');result={};status='review_required'
 async with sessions() as db:
  row=await db.get(Delivery,identity);row.status=status;row.provider_id=result.get('provider_id');row.error=None if status=='accepted' else 'Provider outcome uncertain; review before resending'
  if row.ledger_id and row.provider_id:
   ledger=await db.get(MessageCreditLedger,row.ledger_id)
   if ledger:ledger.provider=result.get('provider');ledger.provider_message_id=row.provider_id;ledger.status='queued'
  await db.commit()

async def receipts(db):
 rows=(await db.scalars(select(Delivery).where(Delivery.status.in_(['accepted','sending','review_required'])).order_by(Delivery.receipt_checked_at.asc().nullsfirst(),Delivery.created_at).limit(200))).all()
 for row in rows:
  row.receipt_checked_at=datetime.utcnow()
  if row.status=='sending':
   if row.attempted_at and row.attempted_at<datetime.utcnow()-timedelta(minutes=5):row.status='review_required';row.error='Interrupted send; reconcile before resending'
  elif row.channel=='email':
   receipt=await db.scalar(select(EmailDeliveryEvent).where(EmailDeliveryEvent.event_id==row.event_id,EmailDeliveryEvent.message_kind.in_(['jp-broadcast:'+row.id,'jp-broadcast-'+row.id])).order_by(EmailDeliveryEvent.occurred_at.desc()).limit(1))
   if receipt and receipt.provider_email_id:
    row.provider_id=receipt.provider_email_id
    if row.ledger_id:
     ledger=await db.get(MessageCreditLedger,row.ledger_id)
     if ledger:ledger.provider_message_id=row.provider_id
   if receipt and receipt.status in ('delivered','bounced','failed','complained'):row.status='delivered' if receipt.status=='delivered' else 'failed';row.error=None if row.status=='delivered' else 'Provider reported '+receipt.status
  elif row.ledger_id:
   ledger=await db.get(MessageCreditLedger,row.ledger_id)
   if ledger and ledger.status=='delivered':row.status='delivered'
   elif ledger and ledger.status in ('failed','refunded','undelivered','rejected'):row.status='failed';row.error='Provider reported delivery failure'
 await db.commit()

async def tick():
 async with AsyncSessionLocal() as db:
  await receipts(db)
  ids=(await db.scalars(select(Delivery.id).where(Delivery.status=='queued').order_by(Delivery.created_at).limit(20))).all()
 semaphore=asyncio.Semaphore(3)
 async def one(id):
  async with semaphore:
   try:await deliver(id)
   except Exception:logger.exception('Junior announcement claim failed')
 await asyncio.gather(*(one(id) for id in ids))
