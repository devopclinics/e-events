import uuid,json
from unittest.mock import AsyncMock
from datetime import datetime
import pytest
from sqlalchemy import select,func
from conftest import _Session
from test_junior_schedule_email import prepared
from app.models import Event,User
from app.junior_models import JuniorMessageDelivery as Delivery,JuniorVolunteerShift as Shift,JuniorMovement
from app.services import junior_broadcasts as broadcasts,junior_message_samples as samples

async def setup_sample(ctx,monkeypatch):
 root,_=await prepared(ctx)
 monkeypatch.setattr(broadcasts.settings,'resend_api_key','offline-provider-fixture')
 async with _Session() as db:
  event=await db.get(Event,ctx.ids['event_a']);event.is_paid=True;event.plan_tier='comp';event.message_credits=50;await db.commit()
 return root

@pytest.mark.asyncio
async def test_schedule_preview_exact_template_self_test_idempotency_and_receipts(ctx,monkeypatch):
 root=await setup_sample(ctx,monkeypatch)
 p=(await ctx.client.post(root+'/team/schedule/email/preview',json={})).json();eid=p['recipients'][0]['event_user_id']
 r=await ctx.client.post(root+'/team/schedule/email/render',json={'event_user_id':eid});assert r.status_code==200,r.text
 visual=r.json();assert 'Your volunteer schedule.' in visual['html'] and visual['test_email']==ctx.ids['user_a'].email
 body={'event_user_id':eid,'fingerprint':visual['fingerprint'],'request_id':str(uuid.uuid4()),'recipient':'not-self@example.com'}
 a=await ctx.client.post(root+'/team/schedule/email/test',json=body);assert a.status_code==200,a.text
 assert (await ctx.client.post(root+'/team/schedule/email/test',json=body)).json()==a.json()
 async with _Session() as db:
  rows=(await db.scalars(select(Delivery))).all();assert len(rows)==1
  assert rows[0].recipient==ctx.ids['user_a'].email and rows[0].context['kind']=='jp_sample'
 sender=AsyncMock(return_value={'accepted':True})
 await broadcasts.deliver(a.json()['delivery_id'],sessions=_Session,sender=sender);sender.assert_awaited_once()
 s=await ctx.client.get(root+'/team/schedule/email/sample-status/'+a.json()['operation_id']);assert s.status_code==200 and s.json()['status']=='accepted'
 ctx.login(ctx.ids['user_b']);assert (await ctx.client.post(root+'/team/schedule/email/render',json={'event_user_id':eid})).status_code in (403,404)

@pytest.mark.asyncio
async def test_changed_or_foreign_schedule_cannot_be_test_sent(ctx,monkeypatch):
 root=await setup_sample(ctx,monkeypatch)
 assert (await ctx.client.post(root+'/team/schedule/email/render',json={'event_user_id':'foreign'})).status_code==404
 p=(await ctx.client.post(root+'/team/schedule/email/preview',json={})).json();eid=p['recipients'][0]['event_user_id']
 visual=(await ctx.client.post(root+'/team/schedule/email/render',json={'event_user_id':eid})).json()
 async with _Session() as db:
  shift=await db.scalar(select(Shift).where(Shift.event_user_id==eid));shift.version+=1;await db.commit()
 assert (await ctx.client.post(root+'/team/schedule/email/test',json={'event_user_id':eid,'fingerprint':visual['fingerprint'],'request_id':str(uuid.uuid4())})).status_code==409
 async with _Session() as db:assert await db.scalar(select(func.count()).select_from(Delivery))==0

@pytest.mark.asyncio
async def test_badge_sample_works_without_ready_guardians_and_does_not_expose_badges(ctx,monkeypatch):
 root=await setup_sample(ctx,monkeypatch)
 r=await ctx.client.post(root+'/badges/email/render',json={});assert r.status_code==200,r.text
 assert 'Sample child' in r.json()['html'] and 'Not valid for check-in or pickup' in r.json()['html']
 a=await ctx.client.post(root+'/badges/email/test',json={'request_id':str(uuid.uuid4())});assert a.status_code==200,a.text
 async with _Session() as db:
  row=await db.get(Delivery,a.json()['delivery_id']);assert row.recipient==ctx.ids['user_a'].email
  assert row.context['sample_person'] is None and 'badge_proof' not in row.context
  assert await db.scalar(select(func.count()).select_from(JuniorMovement))==0
 monkeypatch.setattr(__import__('app.database',fromlist=['x']),'AsyncSessionLocal',_Session)
 email=AsyncMock(return_value=True);monkeypatch.setattr(samples,'send_simple_email',email)
 result=await samples.transport(row);assert result['accepted'] and email.await_count==1
 args=email.await_args;assert args.args[0]==ctx.ids['user_a'].email and args.args[1].startswith('TEST ONLY')
 assert 'Sample child' in args.args[2] and 'Sample sibling' in args.args[2] and 'cid:sample-ward-1' in args.args[2] and 'cid:sample-ward-2' in args.args[2]
 assert len(args.kwargs['attachments'])==2 and args.kwargs['attachments'][0][1].startswith(b'\x89PNG')

@pytest.mark.asyncio
async def test_sample_sms_requires_own_number_confirmation_and_keeps_guardian_batch_empty(ctx,monkeypatch):
 root=await setup_sample(ctx,monkeypatch);monkeypatch.setattr(broadcasts.messaging,'_channel_ready',lambda *args:True);monkeypatch.setattr(broadcasts,'can_use_paid_channels',lambda event:True)
 body={'channel':'sms','request_id':str(uuid.uuid4()),'test_phone':'+12025550123'}
 assert (await ctx.client.post(root+'/badges/email/test',json=body)).status_code==400
 r=await ctx.client.post(root+'/badges/email/test',json={**body,'phone_confirmed':True});assert r.status_code==200,r.text
 async with _Session() as db:
  row=await db.get(Delivery,r.json()['delivery_id']);assert row.recipient==body['test_phone'] and row.body.startswith('TEST ONLY')
  event=await db.get(Event,ctx.ids['event_a']);event.setup_preferences={**(event.setup_preferences or {}),'junior_guardian_badges_enabled':False};await db.commit()
 sender=AsyncMock(return_value={'accepted':True});await broadcasts.deliver(row.id,sessions=_Session,sender=sender);sender.assert_not_awaited()

@pytest.mark.asyncio
async def test_worker_cancels_sample_if_requesting_account_email_changes(ctx,monkeypatch):
 root=await setup_sample(ctx,monkeypatch)
 result=(await ctx.client.post(root+'/badges/email/test',json={'request_id':str(uuid.uuid4())})).json()
 async with _Session() as db:
  user=await db.get(User,ctx.ids['user_a'].id);user.email='new-address@example.com';await db.commit()
 sender=AsyncMock(return_value={'accepted':True});await broadcasts.deliver(result['delivery_id'],sessions=_Session,sender=sender);sender.assert_not_awaited()

@pytest.mark.asyncio
@pytest.mark.parametrize('width',[390,1440])
@pytest.mark.parametrize('browser_name',['chromium','webkit'])
async def test_calendar_readability_and_preview_sample_controls_against_real_api(ctx,monkeypatch,width,browser_name):
 import os
 from pathlib import Path
 from playwright.async_api import async_playwright,expect
 fixture=os.environ.get('JP_MESSAGE_PREVIEW_FIXTURE')
 if not fixture:pytest.skip('Set JP_MESSAGE_PREVIEW_FIXTURE for browser/API checks')
 root=await setup_sample(ctx,monkeypatch)
 people=(await ctx.client.get(root+'/team')).json()['people']
 async with async_playwright() as pw:
  browser=await getattr(pw,browser_name).launch();page=await browser.new_page(viewport={'width':width,'height':960});errors=[];page.on('pageerror',lambda err:errors.append(str(err)))
  async def api(path,method='GET',body=None):
   response=await ctx.client.request(method or 'GET',root+path,json=body)
   if response.status_code not in (200,201):raise RuntimeError(response.text)
   return response.json()
  await page.expose_function('API',api);await page.add_init_script('window.PEOPLE='+json.dumps(people))
  await page.goto(Path(fixture).as_uri())
  await expect(page.locator('.jpc-pod').first).to_be_visible()
  for box in await page.locator('.jpc-shift').evaluate_all('(nodes)=>nodes.map(n=>({h:n.getBoundingClientRect().height,roles:[...n.querySelectorAll(".jpc-pod-role")].map(r=>({top:r.getBoundingClientRect().top-n.getBoundingClientRect().top,bottom:r.getBoundingClientRect().bottom-n.getBoundingClientRect().top}))}))'):
   assert box['h']>=76,box
   assert all(role['top']>=0 and role['bottom']<=box['h'] for role in box['roles']),box
  await page.screenshot(path=str(Path(fixture).parent/f'calendar-{browser_name}-{width}.png'),full_page=True)
  await page.get_by_role('button',name='Email all schedules').click()
  frame=page.frame_locator('iframe[title="Email message preview"]')
  await expect(frame.get_by_role('heading',name='Your volunteer schedule.')).to_be_visible()
  await page.get_by_role('button',name='Send test email to myself',exact=True).click()
  await expect(page.get_by_role('status').filter(has_text='Test to')).to_contain_text('queued')
  await page.screenshot(path=str(Path(fixture).parent/f'email-preview-{browser_name}-{width}.png'),full_page=True)
  await page.get_by_role('button',name='Close email preview',exact=True).click()
  await page.get_by_role('button',name='Send children’s QR badges',exact=False).click()
  await page.get_by_label('Delivery channel').select_option('email')
  await expect(page.frame_locator('iframe[title="Email message preview"]').get_by_text('Sample child',exact=True)).to_be_visible()
  await page.get_by_role('button',name='Send test email to myself',exact=True).click()
  await expect(page.get_by_role('status').filter(has_text='Test to')).to_contain_text('queued')
  await page.get_by_label('Delivery channel').select_option('sms')
  await page.get_by_label('My test mobile number').fill('+12025550123')
  await page.get_by_label('This is my number. Send one test SMS only.').check()
  await expect(page.get_by_role('button',name='Send test SMS to myself')).to_be_enabled()
  assert await page.evaluate('window.CHANGES.length')==0
  assert not errors,errors
  async with _Session() as db:
   messages=(await db.scalars(select(Delivery))).all();assert len(messages)==2
   assert all(m.recipient==ctx.ids['user_a'].email and m.context['kind']=='jp_sample' for m in messages)
  await browser.close()
