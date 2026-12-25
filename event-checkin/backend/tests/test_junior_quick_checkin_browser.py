"""Real optional and standard React flows against isolated ASGI/SQLite only."""
import json,mimetypes,os
from pathlib import Path
from urllib.parse import urlparse
from datetime import datetime
import pytest
from playwright.async_api import async_playwright,expect
from conftest import _Session
from app.models import Event
from app.junior_models import JuniorChild,JuniorConfig
from test_junior_programme import child
from test_junior_daily import clock_setup
OUT=Path(os.environ.get('JUNIOR_QUICK_QA_DIR','/tmp/festio-junior-quick-qa'))
FRONT=Path(__file__).resolve().parents[2]/'frontend'
pytestmark=pytest.mark.skipif(not (OUT/'browser/app.js').exists(),reason='Build the junior-platform browser fixture first')

@pytest.mark.asyncio
@pytest.mark.parametrize('engine,width',[('chromium',1440),('chromium',390),('webkit',1440),('webkit',390)])
@pytest.mark.parametrize('auto_classroom',[False,True])
async def test_optional_checkin_and_standard_fallback(ctx,monkeypatch,engine,width,auto_classroom):
 root,clock=await clock_setup(ctx,monkeypatch);clock[0]=datetime(2026,12,25,15)
 c=await child(ctx,root)
 from test_junior_shared_programme import source
 from app.models import ExperienceStep
 from sqlalchemy import select
 data=await source(ctx,root)
 session_id=next(s['id'] for s in data['sessions'] if s['title']=='Daytime JP')
 async with _Session() as db:
  gala=await db.scalar(select(ExperienceStep).where(ExperienceStep.workflow_id==data['source']['id'],ExperienceStep.key=='gala'));gala.enabled=False;await db.commit()
 if auto_classroom:
  response=await ctx.client.put(root+'/dropoff-classroom-receipt',json={'enabled':True,'expected_enabled':False});assert response.status_code==200,response.text
 async with _Session() as db:
  kid=await db.get(JuniorChild,c['id']);kid.reference='ME-4677'
  cfg=await db.get(JuniorConfig,ctx.ids['event_a']);cfg.dropoff_start_date='2026-12-25'
  await db.commit()
 events=(await ctx.client.get('/api/events')).json();event=next(e for e in events if e['id']==ctx.ids['event_a']);event['id']='junior-qa-event'
 errors=[];actions=[]
 async with async_playwright() as pw:
  browser=await getattr(pw,engine).launch();page=await browser.new_page(viewport={'width':width,'height':1000})
  await page.add_init_script("Date.now=()=>Date.parse('2026-12-25T15:00:00Z')")
  page.on('pageerror',lambda e:errors.append(str(e)))
  async def route(r):
   path=urlparse(r.request.url).path
   if path=='/api/events':await r.fulfill(status=200,json=[event]);return
   if path.startswith('/api/'):
    actual=path.replace('junior-qa-event',ctx.ids['event_a']);query=urlparse(r.request.url).query
    if actual.endswith('/actions'):actions.append(json.loads(r.request.post_data))
    response=await ctx.client.request(r.request.method,actual+('?' +query if query else ''),content=r.request.post_data,headers={'content-type':'application/json'})
    await r.fulfill(status=response.status_code,body=response.content,headers={'content-type':response.headers.get('content-type','application/json')});return
   file=OUT/'browser'/path.lstrip('/')
   if path.startswith('/brand/'):file=FRONT/'public'/path.lstrip('/')
   if not file.is_file():file=OUT/'browser/index.html'
   await r.fulfill(status=200,body=file.read_bytes(),content_type=mimetypes.guess_type(str(file))[0] or 'application/octet-stream')
  await page.route('**/*',route)
  async def navigate(tab):await page.goto('https://festio.test/junior-platform?tab='+tab)
  async def find():
   await page.get_by_role('searchbox',name='Quick find child',exact=True).fill('ME-4677')
   await page.get_by_role('button',name='Find child',exact=True).click()
   await expect(page.get_by_role('dialog',name='Child record: Amina Yusuf',exact=True)).to_be_visible()
  async def close():await page.get_by_role('button',name='Close child record',exact=True).click()
  async def station(value):await page.get_by_label('Quick check-in station',exact=True).select_option(value)
  async def physical():await page.get_by_role('checkbox',name='I witnessed this physical handover and verified the child is present.',exact=True).check()
  try:
   # Default off, even with a direct optional URL. Standard process stays available.
   await navigate('children');await expect(page.get_by_role('searchbox',name='Find child',exact=True)).to_be_visible()
   await expect(page.get_by_role('button',name='Try optional quick check-in →',exact=True)).to_have_count(0)
   # Administrator explicitly offers the new option, through its separate setting.
   await navigate('settings');switch=page.get_by_role('switch',name='Enable optional quick check-in',exact=True)
   await switch.click();await expect(page.get_by_role('switch',name='Turn off optional quick check-in',exact=True)).to_have_attribute('aria-checked','true')
   await navigate('children');await page.get_by_role('button',name='Try optional quick check-in →',exact=True).click()
   await expect(page.get_by_role('heading',name='Quick check-in',exact=True)).to_be_visible()
   await expect(page.get_by_label('Quick check-in station',exact=True)).to_have_value('classroom')
   await page.get_by_role('searchbox',name='Quick find child',exact=True).fill('Amina')
   await page.get_by_role('button',name='Find child',exact=True).click()
   result=page.locator('.jp-quick-results>button').first
   await expect(result).to_contain_text('Amina Yusuf')
   name_box=await result.locator('strong').bounding_box()
   assert name_box['width']>=100
   assert await page.evaluate('document.documentElement.scrollWidth<=innerWidth')
   await page.screenshot(path=str(OUT/f'quick-name-search-{engine}-{width}.png'))
   await station('arrival')
   await find();assert not actions # Lookup never records admission or custody.
   await page.get_by_role('checkbox',name='Child’s convention registration verified in person',exact=True).check()
   await page.get_by_role('button',name='Confirm convention check-in',exact=True).click()
   await expect(page.get_by_role('button',name='Confirm drop-off',exact=True)).to_be_visible()
   assert [a['action'] for a in actions]==['convention_checkin']
   await expect(page.get_by_label('Programme session',exact=True)).to_have_value(session_id)
   # Saved guardian is reused; daily physical checks still require fresh confirmation.
   form=page.locator('.jp-movement-form')
   await expect(form.get_by_role('textbox',name='Adult dropping off',exact=True)).to_have_count(0)
   await form.get_by_role('checkbox',name='Staff verified drop-off in person',exact=True).check()
   await form.get_by_role('group',name='Allergy profile?',exact=True).get_by_role('radio',name='No',exact=True).check()
   await form.get_by_role('group',name='Special accommodation?',exact=True).get_by_role('radio',name='No',exact=True).check()
   await form.get_by_role('checkbox',name='I confirmed both screening answers with the adult today',exact=True).check()
   # Missing physical band prevents submission at the browser form boundary.
   await page.get_by_role('button',name='Confirm drop-off',exact=True).click();await page.wait_for_timeout(100)
   assert len(actions)==1
   await form.get_by_role('checkbox',name='Standard screening wristband physically issued or checked on this child',exact=True).check()
   await page.screenshot(path=str(OUT/f'quick-dropoff-{engine}-{width}.png'))
   await page.get_by_role('button',name='Confirm drop-off',exact=True).click()
   await expect(page.locator('.jp-quick-wait')).to_contain_text('already recorded')
   assert [a['action'] for a in actions]==['convention_checkin','dropoff']
   if not auto_classroom:
    await close();await station('classroom');await find()
    await page.get_by_role('button',name='Confirm classroom arrival',exact=True).click();assert len(actions)==2
    await expect(page.locator('.jp-notice').filter(has_text='Assigned classroom:')).to_contain_text('Group A')
    await physical();await page.get_by_role('button',name='Confirm classroom arrival',exact=True).click();await expect(page.locator('.jp-quick-wait')).to_contain_text('already recorded')
   else:
    saved=(await ctx.client.get(root+'/children/'+c['id'])).json();assert saved['location']=='classroom' and saved['classroom']=='Group A'
    assert not any(a['action']=='classroom' for a in actions)
   await close();await station('movements');await find()
   await form.get_by_label('Accompanying adult',exact=True).fill('QA Volunteer')
   await physical();await page.get_by_role('button',name='Confirm clinic departure',exact=True).click()
   await expect(page.get_by_role('button',name='Confirm return to JP',exact=True)).to_be_visible()
   await close();await station('pickup');await find();await expect(page.locator('.jp-quick-wait')).to_contain_text('still recorded away')
   await expect(page.get_by_role('button',name='Confirm verified pickup',exact=True)).to_have_count(0)
   await close();await station('movements');await find();await physical();await page.get_by_role('button',name='Confirm return to JP',exact=True).click()
   await expect(page.get_by_role('button',name='Confirm clinic departure',exact=True)).to_be_visible()
   if auto_classroom:
    from app.junior_models import JuniorContact
    from app.services import junior_guests as shared
    async with _Session() as db:
     contact=await db.scalar(select(JuniorContact).where(JuniorContact.child_id==c['id']));event_row=await db.get(Event,ctx.ids['event_a']);kid=await db.get(JuniorChild,c['id'])
     shared.set_authorization(event_row,kid,contact.guardian_guest_id,contact.relationship,False);contact.pickup_authorized=False;contact.adult_verified=False;await db.commit()
   await close();await station('pickup');await find()
   detail=(await ctx.client.get(root+'/children/'+c['id'])).json();saved_parent=detail['contacts'][0]
   await expect(page.get_by_role('combobox',name='Authorized collector',exact=True)).to_have_value(saved_parent['id'])
   await expect(page.get_by_role('textbox',name='Collector full name',exact=True)).to_have_count(0)
   await expect(page.get_by_role('textbox',name='Collector phone number',exact=True)).to_have_count(0)
   await expect(page.get_by_role('group',name='Authorized collector',exact=True)).to_contain_text('Maryam Yusuf')
   before_pickup=len(actions);await page.get_by_role('button',name='Confirm verified pickup',exact=True).click();await page.wait_for_timeout(100);assert len(actions)==before_pickup
   await page.screenshot(path=str(OUT/f'quick-pickup-{engine}-{width}.png'))
   collector=page.locator('.jp-movement-form').get_by_role('checkbox');assert await collector.count()>0
   # Same existing collector control and identity verification as standard pickup.
   for box in await collector.all():
    if await box.is_visible() and not await box.is_checked():await box.check()
   await page.get_by_role('button',name='Confirm verified pickup',exact=True).click()
   await expect(page.get_by_role('region',name='Pickup complete',exact=True)).to_be_visible()
   final=(await ctx.client.get(root+'/children/'+c['id'])).json();assert final['location']=='released'
   # One-click standard-record fallback retains the exact same child.
   await page.get_by_role('button',name='Open standard child record',exact=True).click()
   await expect(page.locator('.jp-quick-toolbar')).to_have_count(0)
   await expect(page.get_by_role('heading',name='Amina Yusuf',exact=True)).to_be_visible()
   await close();await page.get_by_role('button',name='Use standard process',exact=True).click()
   await expect(page.get_by_role('searchbox',name='Find child',exact=True)).to_be_visible()
   await page.get_by_role('button',name='Check in a family',exact=True).click()
   await page.get_by_role('searchbox',name='Guardian name, phone or email',exact=True).fill('Maryam')
   await page.get_by_role('button',name='Find guardian',exact=True).click()
   await page.locator('.jpf-matches>button').first.click()
   await page.get_by_role('button',name='Daily JP drop-off',exact=True).click()
   await expect(page.locator('.jpf-session select')).to_have_value(session_id)
   await page.get_by_role('button',name='Back to child search',exact=True).click()
   # Disabling the optional view removes its entry point, preserving the saved result.
   await navigate('settings');await page.get_by_role('switch',name='Turn off optional quick check-in',exact=True).click()
   await expect(page.get_by_role('switch',name='Enable optional quick check-in',exact=True)).to_be_visible()
   await navigate('quick_checkin');await expect(page.get_by_role('heading',name='Quick check-in',exact=True)).to_have_count(0)
   assert (await ctx.client.get(root+'/children/'+c['id'])).json()['location']=='released'
   assert [a['action'] for a in actions]==['convention_checkin','dropoff',*([] if auto_classroom else ['classroom']),'clinic','return','release']
   assert len({a['request_id'] for a in actions})==len(actions)
   assert not errors,errors
  except Exception:
   await page.screenshot(path=str(OUT/f'failure-{engine}-{width}.png'))
   (OUT/f'failure-{engine}-{width}.txt').write_text((await page.locator('body').inner_text())+'\n'+str(errors)+'\n'+json.dumps(actions,default=str))
   raise
  finally:await browser.close()
