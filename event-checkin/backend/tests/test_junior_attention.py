from datetime import datetime,timedelta
import uuid
import pytest
from sqlalchemy import select,func
from conftest import _Session
from app.models import Event,Guest,WhatsAppTemplateSubmission,MessageCreditLedger
from app.junior_models import JuniorAttentionRequest,JuniorNotification,JuniorChild,JuniorConfig,JuniorMovement
from app.services import junior_attention as service,junior_outbox
from test_junior_programme import setup,child,drop,act
from test_junior_permissions import invite

async def prepare(ctx,monkeypatch,practice=False):
 root=await setup(ctx);c=await child(ctx,root);c=await drop(ctx,root,c)
 async with _Session() as db:
  e=await db.get(Event,ctx.ids['event_a']);e.is_paid=True;e.plan_tier='comp';e.message_credits=50;e.message_credits=50
  if practice:e.is_test=True;e.setup_preferences={'junior_practice_source':'isolated-test-source'}
  await db.commit()
 monkeypatch.setattr(service.settings,'smtp_host','offline-test-provider')
 monkeypatch.setattr(service.messaging,'_channel_ready',lambda *args:True)
 monkeypatch.setattr(service,'can_use_paid_channels',lambda event:True)
 detail=(await ctx.client.get(root+'/children/'+c['id'])).json();contact=detail['contacts'][0]
 return root,c,contact

def payload(contact,**kw):return {'request_id':str(uuid.uuid4()),'contact_ids':[contact['id']],'channels':['sms','email'],'reason_key':'diaper','confirmed':True,**kw}

@pytest.mark.asyncio
async def test_default_private_reason_and_no_custody_or_routine_sending_changes(ctx,monkeypatch):
 root,c,contact=await prepare(ctx,monkeypatch)
 async with _Session() as db:before=await db.scalar(select(func.count(JuniorMovement.id)))
 r=await ctx.client.post(root+'/children/'+c['id']+'/attention',json=payload(contact));assert r.status_code==201,r.text
 data=r.json();assert service.DEFAULT_MESSAGE in data['body'] and 'diaper' not in data['body'].lower();assert data['reason']=='A diaper change is needed.'
 assert {d['channel'] for d in data['deliveries']}=={'sms','email'};assert all(d['status']=='queued' for d in data['deliveries'])
 async with _Session() as db:
  assert (await db.get(JuniorConfig,ctx.ids['event_a'])).notifications_enabled is False
  assert (await db.get(JuniorChild,c['id'])).version==c['version']
  assert await db.scalar(select(func.count(JuniorMovement.id)))==before
  rows=(await db.scalars(select(JuniorNotification).where(JuniorNotification.attention_request_id==data['id']))).all()
  assert all(n.movement_id is None for n in rows)

@pytest.mark.asyncio
async def test_staff_discretion_override_is_explicit_and_idempotent(ctx,monkeypatch):
 root,c,contact=await prepare(ctx,monkeypatch);body=payload(contact,include_reason=True,note='  Needs  a clean outfit  ')
 first=await ctx.client.post(root+'/children/'+c['id']+'/attention',json=body);assert first.status_code==201,first.text
 assert 'Reason: Needs a clean outfit' in first.json()['body']
 repeat=await ctx.client.post(root+'/children/'+c['id']+'/attention',json=body);assert repeat.json()['id']==first.json()['id']
 changed=await ctx.client.post(root+'/children/'+c['id']+'/attention',json={**body,'note':'Different request'});assert changed.status_code==409
 second=await ctx.client.post(root+'/children/'+c['id']+'/attention',json=payload(contact));assert second.status_code==409
 async with _Session() as db:assert await db.scalar(select(func.count(JuniorAttentionRequest.id)))==1

@pytest.mark.asyncio
async def test_recipients_presence_confirmation_and_consent_are_enforced(ctx,monkeypatch):
 root,c,contact=await prepare(ctx,monkeypatch);path=root+'/children/'+c['id']+'/attention'
 assert (await ctx.client.post(path,json=payload(contact,confirmed=False))).status_code==400
 assert (await ctx.client.post(path,json=payload(contact,contact_ids=['foreign-contact']))).status_code==404
 async with _Session() as db:
  guardian=await db.get(Guest,contact['guardian_guest_id']);guardian.sms_consent=False;await db.commit()
 r=await ctx.client.post(path,json=payload(contact));assert r.status_code==409 and 'SMS permission' in r.text
 c=await act(ctx,root,c,'release',contact_id=contact['id'],identity_checked=True)
 assert (await ctx.client.post(path,json=payload(contact,channels=['email']))).status_code==409

@pytest.mark.asyncio
async def test_dedicated_attention_permission_does_not_grant_medical_or_contact_directory_access(ctx,monkeypatch):
 root,c,contact=await prepare(ctx,monkeypatch);user,_=await invite(ctx,root,permissions=['checkin']);ctx.login(user)
 path=root+'/children/'+c['id']+'/attention'
 assert (await ctx.client.get(path+'/options')).status_code==403
 ctx.login(ctx.ids['user_a']);person,_=await invite(ctx,root,permissions=['attention']);ctx.login(person)
 options=await ctx.client.get(path+'/options');assert options.status_code==200,options.text
 assert contact['email'] not in options.text and contact['phone'] not in options.text
 assert (await ctx.client.get(root+'/notifications')).status_code==403
 assert (await ctx.client.post(path,json=payload(contact,channels=['email']))).status_code==201
 ctx.login(ctx.ids['user_b']);assert (await ctx.client.get(path)).status_code==404

@pytest.mark.asyncio
async def test_practice_request_is_paused_and_never_calls_provider(ctx,monkeypatch):
 root,c,contact=await prepare(ctx,monkeypatch,True)
 r=await ctx.client.post(root+'/children/'+c['id']+'/attention',json=payload(contact));assert r.status_code==201,r.text
 assert all(d['status']=='paused' for d in r.json()['deliveries'])
 async with _Session() as db:
  (await db.get(JuniorNotification,r.json()['deliveries'][0]['id'])).status='queued';await db.commit()
 called=[]
 async def sender(row):called.append(row.id);return {'accepted':True}
 for delivery in r.json()['deliveries']:await junior_outbox.deliver(delivery['id'],sessions=_Session,sender=sender)
 assert called==[]

@pytest.mark.asyncio
@pytest.mark.parametrize('change',['released','revoked','recipient_changed','expired','sender_inactive'])
async def test_worker_rechecks_presence_authorization_recipient_and_freshness(ctx,monkeypatch,change):
 root,c,contact=await prepare(ctx,monkeypatch)
 r=await ctx.client.post(root+'/children/'+c['id']+'/attention',json=payload(contact,channels=['email']));assert r.status_code==201,r.text
 row_id=r.json()['deliveries'][0]['id']
 async with _Session() as db:
  if change=='released':(await db.get(JuniorChild,c['id'])).location='released'
  elif change=='revoked':(await db.get(Event,ctx.ids['event_a'])).guardian_authorizations={}
  elif change=='recipient_changed':(await db.get(Guest,contact['guardian_guest_id'])).email='new@example.com'
  elif change=='sender_inactive':
   from app.models import User
   (await db.get(User,ctx.ids['user_a'].id)).is_active=False
  else:(await db.get(JuniorAttentionRequest,r.json()['id'])).created_at=datetime.utcnow()-timedelta(minutes=16)
  await db.commit()
 calls=[]
 async def sender(row):calls.append(row.id);return {'accepted':True}
 await junior_outbox.deliver(row_id,sessions=_Session,sender=sender)
 assert not calls
 async with _Session() as db:assert (await db.get(JuniorNotification,row_id)).status=='setup_required'

@pytest.mark.asyncio
async def test_manual_email_delivers_while_routine_updates_paused_and_does_not_retry_uncertain(ctx,monkeypatch):
 root,c,contact=await prepare(ctx,monkeypatch)
 r=await ctx.client.post(root+'/children/'+c['id']+'/attention',json=payload(contact,channels=['email']));assert r.status_code==201,r.text
 notice_id=r.json()['deliveries'][0]['id'];calls=[]
 async def sender(row):calls.append(row.id);raise TimeoutError('Outcome uncertain')
 await junior_outbox.deliver(notice_id,sessions=_Session,sender=sender)
 await junior_outbox.deliver(notice_id,sessions=_Session,sender=sender)
 assert calls==[notice_id]
 async with _Session() as db:assert (await db.get(JuniorNotification,notice_id)).status=='review_required'
 assert (await ctx.client.post(root+'/notifications/'+notice_id+'/retry')).status_code==409

@pytest.mark.asyncio
async def test_whatsapp_requires_correct_approved_template_and_current_consent(ctx,monkeypatch):
 root,c,contact=await prepare(ctx,monkeypatch);path=root+'/children/'+c['id']+'/attention'
 monkeypatch.setattr(service.messaging,'_wa_provider',lambda:'bird')
 async with _Session() as db:
  guardian=await db.get(Guest,contact['guardian_guest_id']);guardian.whatsapp_consent=True
  t=WhatsAppTemplateSubmission(org_id=ctx.ids['org_a'],name='Parent attention',platform_name='test_parent_attention',body=service.GENERIC_TEMPLATE,category='UTILITY',status='pending_review',variables=['event_name','child_name'],sample_values={},bird_project_id='project',bird_channel_template_id='version');db.add(t);await db.commit();tid=t.id
 body=payload(contact,channels=['whatsapp'],whatsapp_template_ref='project:version')
 assert (await ctx.client.post(path,json=body)).status_code==409
 async with _Session() as db:(await db.get(WhatsAppTemplateSubmission,tid)).status='approved';await db.commit()
 assert (await ctx.client.post(path,json={**body,'include_reason':True})).status_code==409
 r=await ctx.client.post(path,json=body);assert r.status_code==201,r.text
 assert 'diaper' not in r.json()['body'].lower()
 calls=[]
 async def sender(row):calls.append(row._attention_params);return {'accepted':True,'provider_id':'wa-provider-id','provider':'bird'}
 await junior_outbox.deliver(r.json()['deliveries'][0]['id'],sessions=_Session,sender=sender)
 async with _Session() as db:
  saved=await db.get(JuniorNotification,r.json()['deliveries'][0]['id']);assert saved.status=='accepted',saved.error
 assert calls and len(calls[0])==2 and 'diaper' not in str(calls).lower()


@pytest.mark.asyncio
async def test_queued_manual_request_stops_when_staff_permission_is_revoked(ctx,monkeypatch):
 root,c,contact=await prepare(ctx,monkeypatch);user,_=await invite(ctx,root,permissions=['attention']);ctx.login(user)
 response=await ctx.client.post(root+'/children/'+c['id']+'/attention',json=payload(contact,channels=['email']))
 assert response.status_code==201,response.text
 async with _Session() as db:
  cfg=await db.get(JuniorConfig,ctx.ids['event_a']);cfg.staff={};await db.commit()
 calls=[]
 async def sender(row):calls.append(row.id);return {'accepted':True}
 rid=response.json()['deliveries'][0]['id'];await junior_outbox.deliver(rid,sessions=_Session,sender=sender)
 assert not calls
 async with _Session() as db:assert (await db.get(JuniorNotification,rid)).status=='setup_required'
