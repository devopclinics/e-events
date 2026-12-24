import uuid
from unittest.mock import AsyncMock
from sqlalchemy import select,func
import pytest
from conftest import _Session
from app.models import Guest
from app.junior_models import JuniorMessageDelivery as Delivery,JuniorContact
from app.services import junior_guardian_badges as badges,junior_broadcasts as broadcasts
from test_junior_programme import setup,child

async def prepared(ctx,monkeypatch):
 root=await setup(ctx);await child(ctx,root,name='Ward One');await child(ctx,root,name='Ward Two');other=await child(ctx,root,guardian=False,name='Other Ward')
 response=await ctx.client.post(root+'/children/'+other['id']+'/contacts',json={'name':'Other Guardian','relationship':'parent','email':'other@example.com','adult_verified':True,'pickup_authorized':True,'notify':True});assert response.status_code in (200,201),response.text
 monkeypatch.setattr(broadcasts.settings,'resend_api_key','offline-fixture-not-a-provider-key')
 return root
async def preview(ctx,root):
 response=await ctx.client.post(root+'/badges/email/preview',json={});assert response.status_code==200,response.text;return response.json()
@pytest.mark.asyncio
async def test_preview_has_only_linked_wards_and_queues_nothing(ctx,monkeypatch):
 root=await prepared(ctx,monkeypatch);p=await preview(ctx,root);assert p['guardian_count']==2 and p['badge_count']==3
 first=next(x for x in p['deliveries'] if x['email']=='maryam@example.com');assert set(first['children'])=={'Ward One','Ward Two'}
 second=next(x for x in p['deliveries'] if x['email']=='other@example.com');assert second['children']==['Other Ward']
 assert 'qr_token' not in str(p) and 'proof' not in str(p)
 async with _Session() as db:assert await db.scalar(select(func.count()).select_from(Delivery))==0
@pytest.mark.asyncio
async def test_send_requires_review_is_idempotent_and_renders_private_pngs(ctx,monkeypatch):
 root=await prepared(ctx,monkeypatch);p=await preview(ctx,root);body={'request_id':str(uuid.uuid4()),'preview_token':p['preview_token'],'confirmed':False,'acknowledge_skips':True}
 assert (await ctx.client.post(root+'/badges/email/send',json=body)).status_code==400
 body['confirmed']=True;first=await ctx.client.post(root+'/badges/email/send',json=body);assert first.status_code==200,first.text
 assert (await ctx.client.post(root+'/badges/email/send',json=body)).json()==first.json()
 sender=AsyncMock(return_value=True);monkeypatch.setattr(badges,'AsyncSessionLocal',_Session);monkeypatch.setattr(badges,'send_simple_email',sender)
 async with _Session() as db:
  rows=(await db.scalars(select(Delivery))).all();assert len(rows)==2;row=next(r for r in rows if r.recipient=='maryam@example.com')
  expected_tokens=set((await db.scalars(select(Guest.qr_token).where(Guest.first_name=='Ward',Guest.last_name.in_(['One','Two'])))).all())
 import qrcode
 original=qrcode.make;encoded=[]
 def record(value):encoded.append(value);return original(value)
 monkeypatch.setattr(qrcode,'make',record)
 assert (await badges.transport(row))['accepted'];assert set(encoded)==expected_tokens;sender.assert_awaited_once();args=sender.call_args
 assert 'Ward One' in args.args[2] and 'Ward Two' in args.args[2] and 'Other Ward' not in args.args[2]
 assert badges.USAGE_NOTICE in args.args[2] and badges.REGULAR_PLATFORM_NOTICE in args.args[2]
 assert 'Each child has a separate, named badge.' in args.args[2]
 assert 'Junior Platform check-in ONLY' in args.args[1]
 assert len(args.kwargs['attachments'])==2 and all(data.startswith(b'\x89PNG') for _,data,_ in args.kwargs['attachments'])
 status=await ctx.client.get(root+'/badges/email/status/'+first.json()['operation_id']);assert status.status_code==200
@pytest.mark.asyncio
async def test_changed_links_invalidate_preview_and_block_queued_mail(ctx,monkeypatch):
 root=await prepared(ctx,monkeypatch);p=await preview(ctx,root);body={'request_id':str(uuid.uuid4()),'preview_token':p['preview_token'],'confirmed':True,'acknowledge_skips':True};sent=(await ctx.client.post(root+'/badges/email/send',json=body)).json()
 async with _Session() as db:
  guardian=await db.scalar(select(Guest).where(Guest.email=='maryam@example.com'));contacts=(await db.scalars(select(JuniorContact).where(JuniorContact.guardian_guest_id==guardian.id))).all()
  for c in contacts:c.notify=False
  await db.commit();row=await db.scalar(select(Delivery).where(Delivery.recipient=='maryam@example.com'));identity=row.id
 body['request_id']=str(uuid.uuid4());assert (await ctx.client.post(root+'/badges/email/send',json=body)).status_code==409
 sender=AsyncMock(return_value={'accepted':True});await broadcasts.deliver(identity,sessions=_Session,sender=sender);sender.assert_not_awaited()
 async with _Session() as db:assert (await db.get(Delivery,identity)).status=='setup_required'
@pytest.mark.asyncio
async def test_only_admin_can_review_and_foreign_ids_cannot_be_selected(ctx,monkeypatch):
 root=await prepared(ctx,monkeypatch)
 assert (await ctx.client.post(root+'/badges/email/preview',json={'guardian_ids':['foreign']})).status_code==409
 ctx.login(ctx.ids['user_b']);assert (await ctx.client.post(root+'/badges/email/preview',json={})).status_code in (403,404)
@pytest.mark.asyncio
async def test_contacts_without_email_permission_are_skipped_and_require_acknowledgement(ctx,monkeypatch):
 root=await prepared(ctx,monkeypatch)
 async with _Session() as db:
  contact=await db.scalar(select(JuniorContact).where(JuniorContact.name=='Other Guardian'));contact.notify=False;await db.commit()
 p=await preview(ctx,root);assert p['guardian_count']==1 and p['skipped']
 r=await ctx.client.post(root+'/badges/email/send',json={'request_id':str(uuid.uuid4()),'preview_token':p['preview_token'],'confirmed':True});assert r.status_code==409

@pytest.mark.asyncio
async def test_shared_email_between_distinct_guardian_identities_is_blocked(ctx,monkeypatch):
 root=await prepared(ctx,monkeypatch)
 async with _Session() as db:
  other=await db.scalar(select(Guest).where(Guest.email=='other@example.com'));other.email='maryam@example.com'
  contact=await db.scalar(select(JuniorContact).where(JuniorContact.guardian_guest_id==other.id));contact.email='maryam@example.com';await db.commit()
 p=await preview(ctx,root);assert p['guardian_count']==0 and any('shared' in x['reason'] for x in p['skipped'])

@pytest.mark.asyncio
async def test_practice_queue_is_paused_and_retired_children_are_excluded(ctx,monkeypatch):
 from datetime import datetime
 from app.models import Event
 from app.junior_models import JuniorChild
 root=await prepared(ctx,monkeypatch)
 async with _Session() as db:
  retired=await db.scalar(select(JuniorChild).where(JuniorChild.name=='Ward Two'));retired.retired_at=datetime.utcnow()
  event=await db.get(Event,ctx.ids['event_a']);event.is_test=True;event.setup_preferences={**(event.setup_preferences or {}),'junior_practice_source':'fixture-source'};await db.commit()
 p=await preview(ctx,root);assert p['badge_count']==2
 response=await ctx.client.post(root+'/badges/email/send',json={'request_id':str(uuid.uuid4()),'preview_token':p['preview_token'],'confirmed':True,'acknowledge_skips':True});assert response.status_code==200,response.text
 assert response.json()['status']=='paused'
 async with _Session() as db:assert all(r.status=='paused' for r in (await db.scalars(select(Delivery))).all())

@pytest.mark.asyncio
async def test_conflicting_duplicate_contact_does_not_disclose_that_child_badge(ctx,monkeypatch):
 root=await prepared(ctx,monkeypatch)
 async with _Session() as db:
  contact=await db.scalar(select(JuniorContact).where(JuniorContact.name=='Maryam Yusuf'))
  other=JuniorContact(child_id=contact.child_id,guardian_guest_id=contact.guardian_guest_id,name=contact.name,relationship='parent',email=contact.email,adult_verified=True,pickup_authorized=True,notify=False,verified_by=ctx.ids['user_a'].id);db.add(other);await db.commit()
 p=await preview(ctx,root);guardian=next(g for g in p['deliveries'] if g['email']=='maryam@example.com');assert len(guardian['children'])==1 and p['skipped']

@pytest.mark.asyncio
async def test_preparing_identification_badges_does_not_require_or_grant_pickup_checks(ctx,monkeypatch):
 root=await prepared(ctx,monkeypatch)
 async with _Session() as db:
  contact=await db.scalar(select(JuniorContact).where(JuniorContact.name=='Other Guardian'));identity=contact.id;contact.adult_verified=False;contact.pickup_authorized=False;await db.commit()
 p=await preview(ctx,root);assert p['guardian_count']==2
 async with _Session() as db:
  contact=await db.get(JuniorContact,identity);assert not contact.adult_verified and not contact.pickup_authorized

@pytest.mark.asyncio
async def test_sms_without_email_sends_only_selected_family_links_and_rechecks_permission(ctx,monkeypatch):
 from services import messaging
 from app.models import Event
 root=await prepared(ctx,monkeypatch)
 monkeypatch.setattr(broadcasts,'can_use_paid_channels',lambda e:True)
 monkeypatch.setattr(messaging,'_channel_ready',lambda *a:True)
 async with _Session() as db:
  guardian=await db.scalar(select(Guest).where(Guest.email=='maryam@example.com'));guardian.email=None
  event=await db.get(Event,ctx.ids['event_a']);event.setup_preferences={**(event.setup_preferences or {}),'junior_guardian_sms_footer':False}
  contacts=(await db.scalars(select(JuniorContact).where(JuniorContact.guardian_guest_id==guardian.id))).all()
  for c in contacts:c.email=None
  await db.commit()
 p=(await ctx.client.post(root+'/badges/email/preview',json={'channel':'sms'})).json()
 assert p['guardian_count']==1 and p['badge_count']==2 and p['deliveries'][0]['phone']=='+12025550146'
 assert 'qr_token' not in str(p)
 async with _Session() as db:assert await db.scalar(select(func.count()).select_from(Delivery))==0
 body={'channel':'sms','request_id':str(uuid.uuid4()),'preview_token':p['preview_token'],'confirmed':True,'acknowledge_skips':True}
 sent=await ctx.client.post(root+'/badges/email/send',json=body);assert sent.status_code==200,sent.text
 assert (await ctx.client.post(root+'/badges/email/send',json=body)).json()==sent.json()
 monkeypatch.setattr(badges,'AsyncSessionLocal',_Session)
 sender=AsyncMock(return_value={'provider_message_id':'offline-sms','status':'queued','provider':'fixture'});monkeypatch.setattr(messaging,'send_custom_sms',sender)
 async with _Session() as db:
  row=await db.scalar(select(Delivery));assert row.channel=='sms' and row.recipient=='+12025550146'
  expected=set((await db.scalars(select(Guest.qr_token).where(Guest.first_name=='Ward',Guest.last_name.in_(['One','Two'])))).all())
  assert not any(t in str(row.context)+row.body for t in expected)
 assert (await badges.transport(row))['accepted']
 import re
 assert set(re.findall(r'https://festio.events/scan/([a-f0-9-]+)',sender.call_args.kwargs['body']))==expected
 assert 'Other Ward' not in sender.call_args.kwargs['body']
 assert badges.USAGE_NOTICE in sender.call_args.kwargs['body'] and badges.REGULAR_PLATFORM_NOTICE in sender.call_args.kwargs['body']
 assert 'Ward One:' in sender.call_args.kwargs['body'] and 'Ward Two:' in sender.call_args.kwargs['body']
 assert sender.await_count==1
 assert p['usage_notice']==badges.USAGE_NOTICE and badges.REGULAR_PLATFORM_NOTICE in p['deliveries'][0]['sms_preview']
 assert sender.call_args.kwargs['include_footer'] is False
 sender.reset_mock()
 async with _Session() as db:
  event=await db.get(Event,ctx.ids['event_a']);event.setup_preferences={**(event.setup_preferences or {}),'junior_guardian_badges_enabled':False};await db.commit()
 await broadcasts.deliver(row.id,sessions=_Session,sender=sender);sender.assert_not_awaited()
 assert not (await badges.transport(row))['accepted']
 assert (await ctx.client.post(root+'/badges/email/preview',json={'channel':'sms'})).json()['guardian_count']==0

@pytest.mark.asyncio
async def test_sms_permission_and_conflicting_shared_phone_hold_badges(ctx,monkeypatch):
 from services import messaging
 root=await prepared(ctx,monkeypatch)
 monkeypatch.setattr(broadcasts,'can_use_paid_channels',lambda e:True);monkeypatch.setattr(messaging,'_channel_ready',lambda *a:True)
 async with _Session() as db:
  other=await db.scalar(select(Guest).where(Guest.email=='other@example.com'));other.phone='+12025550146';other.sms_consent=True
  contact=await db.scalar(select(JuniorContact).where(JuniorContact.guardian_guest_id==other.id));contact.phone=other.phone;contact.sms_consent=True;await db.commit()
 p=(await ctx.client.post(root+'/badges/email/preview',json={'channel':'sms'})).json()
 assert p['guardian_count']==0 and any('Phone shared' in x['reason'] for x in p['skipped'])
 async with _Session() as db:
  other=await db.scalar(select(Guest).where(Guest.email=='other@example.com'));other.phone='+12025550147';other.sms_consent=False
  contact=await db.scalar(select(JuniorContact).where(JuniorContact.guardian_guest_id==other.id));contact.phone=other.phone;contact.sms_consent=False;await db.commit()
 p=(await ctx.client.post(root+'/badges/email/preview',json={'channel':'sms'})).json();assert p['guardian_count']==1


def test_two_child_samples_and_sms_share_the_live_checkin_notice():
 from types import SimpleNamespace
 from app.services.junior_message_samples import SAMPLE_TEXT
 content,images=badges.sample(SimpleNamespace(name='Sample event'))
 assert len(images)==2 and 'Sample child' in content and 'Sample sibling' in content
 for value in (content,SAMPLE_TEXT):
  assert badges.USAGE_NOTICE in value and badges.REGULAR_PLATFORM_NOTICE in value
 assert 'Sample child:' in SAMPLE_TEXT and 'Sample sibling:' in SAMPLE_TEXT
