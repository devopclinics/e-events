import asyncio,json,mimetypes,os
from pathlib import Path
from urllib.parse import urlparse
from datetime import datetime
import pytest
from sqlalchemy import select
from playwright.async_api import async_playwright,expect
from conftest import _Session
from app.models import Event,ExperienceStep
from app.junior_models import JuniorChild
from test_junior_returning import ready
from test_junior_programme import child,drop
from test_junior_daily import release
from test_junior_shared_programme import source
OUT=Path(os.environ.get('JUNIOR_QUICK_QA_DIR','/tmp/festio-junior-returning'))
FRONT=Path(__file__).resolve().parents[2]/'frontend'
pytestmark=pytest.mark.skipif(not (OUT/'browser/app.js').exists(),reason='Build the junior-platform browser fixture first')
@pytest.mark.asyncio
@pytest.mark.parametrize('engine,width',[('chromium',390),('chromium',1440),('webkit',390),('webkit',1440)])
async def test_returning_child_single_confirmation_and_family_saved_screening(ctx,monkeypatch,engine,width):
 root,clock,c=await ready(ctx,monkeypatch)
 clock[0]=datetime(2026,12,25,15);sibling=await child(ctx,root,name='Returning sibling');sibling=await drop(ctx,root,sibling);sibling=await release(ctx,root,sibling);clock[0]=datetime(2026,12,26,15)
 programme=await source(ctx,root)
 async with _Session() as db:
  gala=await db.scalar(select(ExperienceStep).where(ExperienceStep.workflow_id==programme['source']['id'],ExperienceStep.key=='gala'));gala.enabled=False
  kid=await db.get(JuniorChild,c['id']);kid.reference='ME-RETURN'
  await db.commit()
 for path in ['/quick-checkin','/dropoff-classroom-receipt']:
  r=await ctx.client.put(root+path,json={'enabled':True,'expected_enabled':False});assert r.status_code==200,r.text
 events=(await ctx.client.get('/api/events')).json();event=next(e for e in events if e['id']==ctx.ids['event_a']);event['id']='junior-qa-event'
 errors=[];actions=[];api_lock=asyncio.Lock()
 async with async_playwright() as pw:
  browser=await getattr(pw,engine).launch();page=await browser.new_page(viewport={'width':width,'height':1050})
  await page.add_init_script("Date.now=()=>Date.parse('2026-12-26T15:00:00Z')")
  page.on('pageerror',lambda e:errors.append(str(e)))
  async def route(r):
   path=urlparse(r.request.url).path
   if path=='/api/events':await r.fulfill(status=200,json=[event]);return
   if path.startswith('/api/'):
    actual=path.replace('junior-qa-event',ctx.ids['event_a']);query=urlparse(r.request.url).query
    if actual.endswith('/actions'):actions.append(json.loads(r.request.post_data))
    async with api_lock:response=await ctx.client.request(r.request.method,actual+('?' +query if query else ''),content=r.request.post_data,headers={'content-type':'application/json'})
    await r.fulfill(status=response.status_code,body=response.content,headers={'content-type':response.headers.get('content-type','application/json')});return
   file=OUT/'browser'/path.lstrip('/')
   if path.startswith('/brand/'):file=FRONT/'public'/path.lstrip('/')
   if not file.is_file():file=OUT/'browser/index.html'
   await r.fulfill(status=200,body=file.read_bytes(),content_type=mimetypes.guess_type(str(file))[0] or 'application/octet-stream')
  await page.route('**/*',route)
  async def find():
   await page.get_by_role('searchbox',name='Quick find child',exact=True).fill('ME-RETURN');await page.get_by_role('button',name='Find child',exact=True).click()
   await expect(page.get_by_role('region',name='Returning child drop-off',exact=True)).to_be_visible()
  try:
   await page.goto('https://festio.test/junior-platform?tab=quick_checkin')
   await page.get_by_label('Quick check-in station',exact=True).select_option('arrival');await find()
   form=page.locator('.jp-movement-form');await expect(form.locator('input[type=checkbox]')).to_have_count(0)
   await expect(form).to_contain_text('Maryam Yusuf');await expect(form).to_contain_text('required wristbands today')
   await page.get_by_role('button',name='Review / change today’s details',exact=True).click();await expect(form.locator('input[type=checkbox]').first).to_be_visible()
   await page.get_by_role('button',name='Close child record',exact=True).click();await find()
   await page.screenshot(path=str(OUT/f'returning-ready-{engine}-{width}.png'))
   await page.get_by_role('button',name='Confirm drop-off',exact=True).click();await expect(page.locator('.jp-quick-wait')).to_be_visible()
   assert len(actions)==1 and actions[0]['reuse_previous_screening'] and actions[0]['returning_bands_checked'] and actions[0]['identity_checked']
   async with api_lock:saved=(await ctx.client.get(root+'/children/'+c['id'])).json()
   assert saved['location']=='classroom' and saved['programme_date']=='2026-12-26'
   await page.get_by_role('button',name='Close child record',exact=True).click();await page.get_by_role('button',name='Use standard process',exact=True).click();await page.get_by_role('button',name='Check in a family',exact=True).click()
   await page.get_by_role('searchbox',name='Guardian name, phone or email',exact=True).fill('Maryam');await page.get_by_role('button',name='Find guardian',exact=True).click();await page.locator('.jpf-matches>button').first.click()
   await page.get_by_role('button',name='Daily JP drop-off',exact=True).click();await page.get_by_role('button',name='Select eligible children',exact=True).click()
   await expect(page.locator('.jpf-confirm')).to_contain_text('1 children selected')
   await page.locator('.jpf-confirm input[type=checkbox]').first.check();await page.get_by_role('button',name='Confirm drop-off for 1 children',exact=True).click()
   await expect(page.locator('.jpf-results')).to_contain_text('In assigned classroom')
   assert len(actions)==2 and actions[1]['reuse_previous_screening']
   assert not errors,errors
  except Exception:
   await page.screenshot(path=str(OUT/f'returning-failure-{engine}-{width}.png'));(OUT/f'returning-failure-{engine}-{width}.txt').write_text((await page.locator('body').inner_text())+'\n'+str(errors));raise
  finally:await browser.close()
