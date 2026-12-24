from datetime import datetime
import pytest
from sqlalchemy import select,func
from conftest import _Session
from test_junior_programme import setup,child
from app.models import Guest,Event
from app.junior_models import JuniorChild,JuniorMovement,JuniorNotification,JuniorMessageDelivery,JuniorAudit

async def assigned(ctx,reference='ME-4677',name='Sample participant'):
 root=await setup(ctx);c=await child(ctx,root,name=name)
 async with _Session() as db:
  record=await db.get(JuniorChild,c['id']);record.reference=reference;await db.commit()
 return root,c

@pytest.mark.asyncio
@pytest.mark.parametrize('payload',['ME-4677','me-4677','  ME-4677\n'])
async def test_printed_participant_id_opens_exact_child_without_admission_or_movements(ctx,payload):
 root,c=await assigned(ctx)
 async with _Session() as db:
  counts={model.__name__:await db.scalar(select(func.count()).select_from(model)) for model in (Guest,JuniorChild,JuniorMovement,JuniorNotification,JuniorMessageDelivery,JuniorAudit)}
  before=await db.get(JuniorChild,c['id']);version=before.version
 response=await ctx.client.post(root+'/resolve',json={'token':payload})
 assert response.status_code==200,response.text
 assert response.json()=={'child_id':c['id'],'guest_id':c['guest_id']}
 async with _Session() as db:
  for model in (Guest,JuniorChild,JuniorMovement,JuniorNotification,JuniorMessageDelivery,JuniorAudit):assert await db.scalar(select(func.count()).select_from(model))==counts[model.__name__]
  record=await db.get(JuniorChild,c['id']);guest=await db.get(Guest,c['guest_id'])
  assert record.version==version and record.location=='not_arrived' and not guest.admitted

@pytest.mark.asyncio
async def test_festio_tokens_urls_and_internal_badges_remain_compatible(ctx):
 root,c=await assigned(ctx)
 async with _Session() as db:
  guest=await db.get(Guest,c['guest_id']);tokens=[guest.qr_token,guest.invite_token,'https://festio.events/scan/'+guest.qr_token,'festio-jp:'+c['id']]
 for token in filter(None,tokens):
  r=await ctx.client.post(root+'/resolve',json={'token':token});assert r.status_code==200,r.text
  assert r.json()['child_id']==c['id']

@pytest.mark.asyncio
async def test_participant_id_lookup_is_exact_and_event_bound(ctx):
 root,c=await assigned(ctx)
 blank=await child(ctx,root,name='No participant ID')
 async with _Session() as db:
  blank_row=await db.get(JuniorChild,blank['id']);blank_row.reference=''
  other_event=Event(org_id=ctx.ids['org_b'],name='Other event',couples_name='Other',event_date=datetime(2026,12,25),checkin_base_url='http://test');db.add(other_event);await db.flush()
  other_guest=Guest(event_id=other_event.id,first_name='Other event',last_name='child',is_junior=True,rsvp_guest_type='junior')
  db.add(other_guest);await db.flush()
  db.add(JuniorChild(event_id=other_event.id,guest_id=other_guest.id,name='Other event child',reference='ME-9999',age_group='Group A',classroom='Group A'));await db.commit()
 for token in ['   ','ME-467','4677','NE-4677','ME-9999','https://unrecognized.example/ME-4677']:
  r=await ctx.client.post(root+'/resolve',json={'token':token});assert r.status_code==404,(token,r.text)
 ctx.login(ctx.ids['user_b']);assert (await ctx.client.post(root+'/resolve',json={'token':'ME-4677'})).status_code in (403,404)

@pytest.mark.asyncio
async def test_case_variant_duplicate_ids_require_review_instead_of_selecting_a_child(ctx):
 root,c=await assigned(ctx);other=await child(ctx,root,name='Other participant')
 async with _Session() as db:
  record=await db.get(JuniorChild,other['id']);record.reference='me-4677';await db.commit()
 r=await ctx.client.post(root+'/resolve',json={'token':'ME-4677'})
 assert r.status_code==409 and 'more than one child' in r.json()['detail']

@pytest.mark.asyncio
async def test_retired_and_non_junior_participant_ids_do_not_resolve(ctx):
 root,c=await assigned(ctx)
 async with _Session() as db:
  record=await db.get(JuniorChild,c['id']);record.retired_at=datetime.utcnow();await db.commit()
 assert (await ctx.client.post(root+'/resolve',json={'token':'ME-4677'})).status_code==404
 async with _Session() as db:
  record=await db.get(JuniorChild,c['id']);record.retired_at=None
  guest=await db.get(Guest,c['guest_id']);guest.is_junior=False;guest.rsvp_guest_type='adult'
  event=await db.get(Event,ctx.ids['event_a']);event.guardian_authorizations={k:v for k,v in (event.guardian_authorizations or {}).items() if k!=guest.id};await db.commit()
 assert (await ctx.client.post(root+'/resolve',json={'token':'ME-4677'})).status_code==409

@pytest.mark.asyncio
async def test_participant_ids_respect_assigned_classrooms(ctx):
 from test_junior_permissions import invite
 from test_junior_access_profiles import save
 from app.junior_models import JuniorVolunteerProfile
 root,a=await assigned(ctx);b=await child(ctx,root,name='Other room child');user,eid=await invite(ctx,root)
 async with _Session() as db:
  record=await db.get(JuniorChild,b['id']);record.reference='ME-9999';record.classroom='Group B'
  profile=await db.get(JuniorVolunteerProfile,eid);profile.classrooms=['Group A'];await db.commit()
 r=await save(ctx,root,eid,'classroom_staff',scope='assigned');assert r.status_code==200,r.text
 ctx.login(user)
 r=await ctx.client.post(root+'/resolve',json={'token':'ME-4677'});assert r.status_code==200,r.text
 r=await ctx.client.post(root+'/resolve',json={'token':'ME-9999'});assert r.status_code==404,r.text

@pytest.mark.asyncio
@pytest.mark.parametrize('width',[390,1440])
@pytest.mark.parametrize('browser_name',['chromium','webkit'])
async def test_printed_id_qr_decodes_and_resolves_through_real_api(ctx,width,browser_name):
 import os
 from pathlib import Path
 import qrcode
 from playwright.async_api import async_playwright,expect
 fixture=os.environ.get('JP_PARTICIPANT_QR_FIXTURE')
 if not fixture:pytest.skip('Set JP_PARTICIPANT_QR_FIXTURE for decoder/API checks')
 root,c=await assigned(ctx)
 async with _Session() as db:movement_count=await db.scalar(select(func.count()).select_from(JuniorMovement))
 image=Path(fixture).parent/f'printed-id-{browser_name}-{width}.png';qrcode.make('ME-4677').save(image)
 async with async_playwright() as pw:
  browser=await getattr(pw,browser_name).launch();page=await browser.new_page(viewport={'width':width,'height':900})
  async def resolve(raw):
   response=await ctx.client.post(root+'/resolve',json={'token':raw})
   if response.status_code!=200:raise RuntimeError(response.text)
   return response.json()
  await page.expose_function('RESOLVE',resolve);await page.goto(Path(fixture).as_uri())
  await page.get_by_label('Printed participant QR image').set_input_files(image)
  await expect(page.locator('#decoded')).to_have_text('ME-4677')
  await expect(page.locator('#child')).to_have_text(c['id'])
  await expect(page.locator('#error')).to_have_text('')
  async with _Session() as db:
   assert await db.scalar(select(func.count()).select_from(JuniorMovement))==movement_count
   guest=await db.get(Guest,c['guest_id']);assert not guest.admitted
  await page.screenshot(path=str(Path(fixture).parent/f'decoder-{browser_name}-{width}.png'),full_page=True)
  await browser.close()
