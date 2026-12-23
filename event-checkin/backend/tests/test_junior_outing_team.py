from datetime import datetime,timezone
import pytest
from sqlalchemy import select
from conftest import _Session
from test_junior_programme import setup,child,drop,act
from test_junior_team import add,person,shifts,users
from app.junior_models import JuniorOutingMember,JuniorVolunteerShift as Shift

async def fixture(ctx):
 root=await setup(ctx);c=await child(ctx,root);c=await drop(ctx,root,c);c=await act(ctx,root,c,'classroom')
 people,_=await add(ctx,root,[person('chaperone@example.com',staff_type='teacher')],notify_email=False)
 assigned,_=await shifts(ctx,root,people['event_user_ids'],classroom=None,station='Outing chaperone',reminders_enabled=False)
 outing=(await ctx.client.post(root+'/outings',json={'name':'TEST Outing','outing_date':datetime.now(timezone.utc).date().isoformat(),'child_ids':[c['id']],'permission_verified':True})).json()['id']
 return root,c,outing,assigned[0],(await users(people['event_user_ids']))[0]

@pytest.mark.asyncio
async def test_assign_outing_team_is_versioned_scoped_and_has_no_movements(ctx):
 root,c,oid,shift,user=await fixture(ctx);url=root+'/outings/'+oid+'/team'
 options=await ctx.client.get(url+'/options');assert options.status_code==200;assert options.json()['members'][0]['shift_id']==shift['id']
 r=await ctx.client.put(url,json={'version':0,'shift_ids':[shift['id']],'source_label':'Final Teacher Schedule F21','handover_note':'Return handover 3–4 pm','handover_classrooms':{shift['id']:'Group A'}});assert r.status_code==200,r.text
 assert r.json()['handover_note']=='Return handover 3–4 pm' and r.json()['members'][0]['handover_classroom']=='Group A'
 assert r.json()['scheduled_count']==1 and r.json()['on_duty_count']==0 and r.json()['assignments_valid']
 assert (await ctx.client.put(url,json={'version':0,'shift_ids':[shift['id']]})).status_code==409
 assert (await ctx.client.put(url,json={'version':1,'shift_ids':['foreign']})).status_code==409
 assert (await ctx.client.put(url,json={'version':1,'shift_ids':[shift['id']],'handover_classrooms':{shift['id']:'Foreign room'}})).status_code==400
 assert (await ctx.client.put(url,json={'version':1,'shift_ids':[shift['id'],shift['id']]})).status_code==400
 before=(await ctx.client.get(root+'/outings')).json()[0];assert before['departed']==before['returned']==0;assert before['staff_team']['members'][0]['name']=='One volunteer'
 ctx.login(user);assert (await ctx.client.put(url,json={'version':1,'shift_ids':[]})).status_code==403
 ctx.login(ctx.ids['user_b']);assert (await ctx.client.get(url+'/options')).status_code==404

@pytest.mark.asyncio
async def test_outing_checkout_requires_all_children_returned_and_keeps_team_history(ctx):
 root,c,oid,shift,user=await fixture(ctx);url=root+'/outings/'+oid+'/team'
 assert (await ctx.client.put(url,json={'version':0,'shift_ids':[shift['id']]})).status_code==200
 ctx.login(user);assert (await ctx.client.post(root+'/team/shifts/'+shift['id']+'/checkin',json={'version':1,'physically_present':True})).status_code==200
 ctx.login(ctx.ids['user_a']);c=await act(ctx,root,c,'outing_depart',outing_id=oid)
 assert (await ctx.client.put(url,json={'version':1,'shift_ids':[]})).status_code==409
 ctx.login(user);r=await ctx.client.post(root+'/team/shifts/'+shift['id']+'/checkout',json={'version':1,'physically_present':True});assert r.status_code==409,r.text
 ctx.login(ctx.ids['user_a']);listing=(await ctx.client.get(root+'/outings')).json()[0];assert listing['staff_team']['on_duty_count']==1
 c=await act(ctx,root,c,'outing_return',outing_id=oid)
 ctx.login(user);r=await ctx.client.post(root+'/team/shifts/'+shift['id']+'/checkout',json={'version':1,'physically_present':True});assert r.status_code==200,r.text
 assert (await ctx.client.post(root+'/team/shifts/'+shift['id']+'/checkout',json={'version':1,'physically_present':True})).status_code==200

@pytest.mark.asyncio
async def test_classroom_disabled_and_wrong_day_shifts_cannot_be_chaperone_assignments(ctx):
 root,c,oid,shift,user=await fixture(ctx);url=root+'/outings/'+oid+'/team'
 async with _Session() as db:
  row=await db.get(Shift,shift['id']);row.plan={**row.plan,'classroom':'Group A'};await db.commit()
 assert (await ctx.client.put(url,json={'version':0,'shift_ids':[shift['id']]})).status_code==409
 async with _Session() as db:
  row=await db.get(Shift,shift['id']);row.plan={**row.plan,'classroom':None};row.enabled=False;await db.commit()
 assert (await ctx.client.put(url,json={'version':0,'shift_ids':[shift['id']]})).status_code==409


def test_classroom_movement_permission_records_outings_without_pickup_or_admin():
 from app.services.junior_permissions import principal,can
 role=principal({'role':'volunteer','permissions':['roster','movements'],'schema':2})
 assert can(role,'outing_movement') and can(role,'checkin')
 assert not can(role,'outings') and not can(role,'pickup') and not can(role,'dropoff') and not can(role,'volunteers')

@pytest.mark.asyncio
@pytest.mark.parametrize('width',[390,1440])
@pytest.mark.parametrize('browser_name',['chromium','webkit'])
async def test_outing_team_component_saves_against_real_api(ctx,width,browser_name):
 import os
 from pathlib import Path
 fixture_path=os.environ.get('JP_OUTING_UI_FIXTURE')
 if not fixture_path:pytest.skip('Set JP_OUTING_UI_FIXTURE for the browser/API rehearsal')
 from playwright.async_api import async_playwright,expect
 root,c,oid,shift,user=await fixture(ctx)
 initial=next(x for x in (await ctx.client.get(root+'/outings')).json() if x['id']==oid)
 async with async_playwright() as pw:
  browser=await getattr(pw,browser_name).launch();page=await browser.new_page(viewport={'width':width,'height':900});errors=[];page.on('pageerror',lambda err:errors.append(str(err)))
  async def api(path,method,body):
   r=await ctx.client.request(method,root+path,json=body)
   if r.status_code not in (200,201):raise RuntimeError(r.text)
   return r.json()
  await page.expose_function('API',api);await page.add_init_script('window.INITIAL='+__import__('json').dumps(initial))
  await page.goto(Path(fixture_path).as_uri());await page.get_by_role('button',name='Manage outing team').click()
  await page.get_by_role('checkbox',name='One volunteer').click();await page.get_by_role('button',name='Save outing team').click()
  await expect(page.get_by_text('1 assigned · 0 checked in',exact=True)).to_be_visible();await expect(page.get_by_text('Not arrived',exact=True)).to_be_visible()
  await page.screenshot(path=str(Path(fixture_path).parent.parent/f'crew-{browser_name}-{width}.png'),full_page=True)
  assert not errors,errors
  result=(await ctx.client.get(root+'/outings')).json()[0];assert result['staff_team']['scheduled_count']==1 and result['departed']==result['returned']==0
  await browser.close()
