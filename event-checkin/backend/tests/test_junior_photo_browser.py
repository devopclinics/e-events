"""Real React workspace + real API/SQLite, synthetic families, no providers."""
import json,mimetypes,os
from pathlib import Path
from urllib.parse import urlparse
import pytest
playwright=pytest.importorskip('playwright.async_api')
async_playwright=playwright.async_playwright
expect=playwright.expect
from test_junior_photo_consent import prepared

OUT=Path(os.environ.get('JUNIOR_PHOTO_QA_DIR','/tmp/festio-photo-consent-browser'))
pytestmark=pytest.mark.skipif(not (OUT/'browser/app.js').exists(),reason='Build junior-platform-fixture.mjs with JUNIOR_PREVIEW_DIR=$JUNIOR_PHOTO_QA_DIR/browser first')
FRONT=Path(__file__).resolve().parents[2]/'frontend'
@pytest.mark.asyncio
@pytest.mark.parametrize('engine,width',[('chromium',1440),('chromium',390),('webkit',1440),('webkit',390)])
async def test_photo_workflow_real_workspace_and_api(ctx,engine,width):
 root,c=await prepared(ctx);events=await ctx.client.get('/api/events');assert events.status_code==200
 event=next(e for e in events.json() if e['id']==ctx.ids['event_a']);event['id']='junior-qa-event'
 errors=[];bad=[]
 async with async_playwright() as p:
  browser=await getattr(p,engine).launch();page=await browser.new_page(viewport={'width':width,'height':1000},accept_downloads=True)
  page.on('pageerror',lambda e:errors.append(str(e)))
  async def route(r):
   path=urlparse(r.request.url).path
   if path=='/api/events':await r.fulfill(status=200,json=[event]);return
   if path.startswith('/api/'):
    actual=path.replace('junior-qa-event',ctx.ids['event_a']);query=urlparse(r.request.url).query
    response=await ctx.client.request(r.request.method,actual+('?' +query if query else ''),content=r.request.post_data,headers={'content-type':'application/json'})
    if response.status_code>=400:bad.append({'path':actual,'status':response.status_code,'body':response.text[:200]})
    await r.fulfill(status=response.status_code,body=response.content,headers={'content-type':response.headers.get('content-type','application/json')});return
   candidate=OUT/'browser'/path.lstrip('/')
   if path.startswith('/brand/'):candidate=FRONT/'public'/path.lstrip('/')
   if not candidate.is_file():candidate=OUT/'browser/index.html'
   await r.fulfill(status=200,body=candidate.read_bytes(),content_type=mimetypes.guess_type(str(candidate))[0] or 'application/octet-stream')
  await page.route('**/*',route)
  try:
   await page.goto('https://festio.test/junior-platform?tab=children')
   search=page.get_by_role('searchbox',name='Find child',exact=True)
   await search.fill('Amina')
   await page.get_by_role('button',name='Open Amina Yusuf',exact=True).click()
   panel=page.get_by_role('region',name='Photography permission for Amina Yusuf')
   await expect(panel).to_be_visible()
   await expect(panel.get_by_text('Photo permission not recorded · No photos',exact=True)).to_be_visible()
   await expect(panel.locator('input[type=radio]:checked')).to_have_count(0)
   await panel.get_by_label('Internal records and public sharing',exact=False).check()
   await panel.get_by_label('Photography guardian',exact=True).select_option(c['contacts'][0]['id'])
   await panel.get_by_label('I verified this person is the child’s parent or legal guardian.').check()
   await panel.get_by_label('I explained the uses above and the guardian confirmed this choice.').check()
   await panel.get_by_role('button',name='Save photography choice',exact=True).click()
   await expect(panel.get_by_text('Photos: public sharing allowed',exact=True)).to_be_visible()
   await page.screenshot(path=str(OUT/f'e2e-{engine}-{width}-public.png'))
   await panel.get_by_text('Record or update with parent / legal guardian',exact=True).click()
   await panel.get_by_label('No photos or video',exact=True).check()
   await panel.get_by_label('Photography guardian',exact=True).select_option(c['contacts'][0]['id'])
   await panel.get_by_label('I verified this person is the child’s parent or legal guardian.').check()
   await panel.get_by_label('I explained the uses above and the guardian confirmed this choice.').check()
   await panel.get_by_role('button',name='Save photography choice',exact=True).click()
   await expect(panel.get_by_text('No photos / video',exact=True)).to_be_visible()
   detail=(await ctx.client.get(root+'/children/'+c['id'])).json();assert detail['location']=='not_arrived' and detail['photo_consent']['choice']=='declined'
   await page.get_by_role('button',name='Close child record',exact=True).click()
   await page.goto('https://festio.test/junior-platform?tab=reports')
   select=page.get_by_label('Report section',exact=True)
   await select.select_option('photo_consent')
   filt=page.get_by_label('Filter photography permission',exact=True);await filt.select_option('declined')
   await expect(page.locator('.jpr-record strong').filter(has_text='Amina Yusuf')).to_be_visible()
   await filt.select_option('public');await expect(page.get_by_role('heading',name='No activity recorded yet')).to_be_visible()
   await filt.select_option('declined')
   async with page.expect_download() as download:
    await page.get_by_role('button',name='Export data as CSV',exact=True).click()
   file=await download.value;target=OUT/f'e2e-{engine}-{width}.csv';await file.save_as(target)
   assert 'Photography permission' in target.read_text() and 'No photos or video' in target.read_text()
   await expect(page.get_by_role('button',name='Download report PDF',exact=True)).to_be_enabled(timeout=20000)
   async with page.expect_download() as download:
    await page.get_by_role('button',name='Download report PDF',exact=True).click()
   file=await download.value;target=OUT/f'e2e-{engine}-{width}.pdf';await file.save_as(target);assert target.read_bytes().startswith(b'%PDF')
   await page.screenshot(path=str(OUT/f'e2e-{engine}-{width}-report.png'))
   await page.goto('https://festio.test/junior-platform?tab=children')
   await page.get_by_role('button',name='Check in a family',exact=True).click()
   await page.get_by_label('Guardian name, phone or email',exact=True).fill('Maryam')
   await page.get_by_role('button',name='Find guardian',exact=True).click()
   await page.locator('.jpf-matches button').filter(has_text='Maryam Yusuf').click()
   family=page.get_by_role('region',name='Photography permission for Amina Yusuf')
   await family.get_by_text('Record or update with parent / legal guardian',exact=True).click()
   await family.get_by_label('Internal event records only',exact=False).check()
   await family.get_by_label('Photography guardian',exact=True).select_option(c['contacts'][0]['id'])
   await family.get_by_label('I verified this person is the child’s parent or legal guardian.').check()
   await family.get_by_label('I explained the uses above and the guardian confirmed this choice.').check()
   await family.get_by_role('button',name='Save photography choice',exact=True).click()
   await expect(family.get_by_text('Photos: internal only',exact=True)).to_be_visible()
   await page.get_by_role('checkbox',name='Select Amina Yusuf',exact=True).check()
   await page.get_by_label('I verified the selected children’s registration and physical presence.',exact=True).check()
   await page.get_by_role('button',name='Check in 1 children',exact=True).click()
   await expect(page.locator('.jpf-results')).to_contain_text('Checked in')
   detail=(await ctx.client.get(root+'/children/'+c['id'])).json();assert detail['convention_admitted'] and detail['photo_consent']['choice']=='internal'
   await page.goto('https://festio.test/junior-platform?tab=settings')
   toggle=page.get_by_label('Ask parents / legal guardians for photography permission at check-in',exact=True)
   await expect(toggle).to_be_checked();await toggle.uncheck()
   async with page.expect_response(lambda r:r.request.method=='PUT' and r.url.endswith('/config')) as response:
    await page.get_by_role('button',name='Save access, schedule & notifications',exact=True).click()
   assert (await response.value).status==200
   await expect(toggle).not_to_be_checked()
   cfg=(await ctx.client.get(root+'/config')).json();assert not cfg['photo_consent_policy']['enabled']
   detail=(await ctx.client.get(root+'/children/'+c['id'])).json();assert detail['photo_consent']['choice']=='internal'
   await page.wait_for_load_state('networkidle')
   assert not errors,errors
   assert not bad,bad
  except Exception:
   await page.screenshot(path=str(OUT/f'failure-{engine}-{width}.png'))
   (OUT/f'failure-{engine}-{width}.txt').write_text((await page.locator('body').inner_text())+'\nERRORS '+str(errors)+'\nAPI '+str(bad))
   raise
  finally:await browser.close()
