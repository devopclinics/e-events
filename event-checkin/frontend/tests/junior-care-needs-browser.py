# Run after building junior-platform-fixture.mjs with JUNIOR_PREVIEW_STANDALONE=1.
# Set JP_CARE_QA_DIR to the directory containing fixture/; uses local synthetic data only.
from pathlib import Path
import os
from http.server import ThreadingHTTPServer,SimpleHTTPRequestHandler
from threading import Thread
from functools import partial
import json
from playwright.sync_api import sync_playwright,expect
out=Path(os.environ['JP_CARE_QA_DIR']).resolve()
server=ThreadingHTTPServer(('127.0.0.1',0),partial(SimpleHTTPRequestHandler,directory=str(out/'fixture')))
Thread(target=server.serve_forever,daemon=True).start()
base='http://127.0.0.1:'+str(server.server_port)
kids=[dict(id='a',name='Amira Example',reference='A-1001',classroom='Room A',age_group='Age 4',location='classroom',allergy=True,allergy_cleared=True,allergy_notes='Peanut',accommodation=False,version=1),dict(id='b',name='Idris Example',reference='B-1002',classroom='Room B',location='classroom',allergy=False,allergy_notes='Reported in source registration, pending guardian and screening review: Dust',accommodation=True,accommodation_cleared=False,accommodation_notes='Quieter space',version=1),dict(id='c',name='No needs Example',reference='C-1003',classroom='Room A',location='released',allergy=False,allergy_notes='Source registration: N/A. Not verified by on-site screening.',accommodation=False,version=1),dict(id='d',name='Pending Example',reference='D-1004',classroom='Room A',location='released',allergy=True,allergy_cleared=False,allergy_notes='Dairy',accommodation=False,version=1)]
results=[]
with sync_playwright() as pw:
 for engine in ['chromium','webkit']:
  browser=getattr(pw,engine).launch(headless=True)
  for width in [390,1440]:
   context=browser.new_context(viewport={'width':width,'height':1000},accept_downloads=True)
   page=context.new_page();errors=[];writes=[];unknown=[]
   page.on('pageerror',lambda e:errors.append(str(e)))
   state={'support':True,'export':True,'scoped':False}
   def api(route):
    req=route.request;path=req.url.split('/api',1)[1].split('?')[0]
    if req.method!='GET':writes.append((req.method,path))
    cfg=dict(enabled=True,role='supervisor',permission_schema=2,permissions=['roster','dropoff','pickup','movements','children']+(['support'] if state['support'] else [])+(['export_reports'] if state['export'] else []),can_configure=False,classrooms=['Room A','Room B'],classroom_scope='all',staff={},today='2026-12-26',quick_checkin_enabled=True,programme_configured=False,guardian_badges_enabled=False)
    event=dict(id='junior-qa-event',name='JP Care QA',junior_program_enabled=True,timezone='America/Chicago',setup_preferences={})
    if path=='/events':data=[event]
    elif path=='/events/junior-qa-event':data=event
    elif path.endswith('/config'):data=cfg
    elif path.endswith('/children'):data=[k for k in kids if k['classroom']=='Room A'] if state['scoped'] else kids
    elif path.endswith('/team/mine'):data={'shifts':[]}
    elif path.endswith('/programme'):data=None
    elif path.endswith('/children/a'):data={**kids[0],'contacts':[],'history':[],'movements':[],'today':'2026-12-26','screening_profile':{}}
    elif any(path.endswith('/'+v) for v in ['outings','inventory','notifications','guests']):data=[]
    else:unknown.append(path);data=[]
    route.fulfill(json=data)
   page.route('**/api/**',api)
   page.goto(base+'/?tab=children')
   expect(page.get_by_role('heading',name='Find a junior',exact=True)).to_be_visible()
   page.get_by_role('button',name='Care needs',exact=True).click()
   expect(page.locator('.jp-care-table tbody tr')).to_have_count(3)
   expect(page.get_by_text('No needs Example',exact=True)).to_have_count(0)
   expect(page.get_by_text('Desk reviewed',exact=True).last).to_be_visible()
   page.get_by_role('button',name='Show records').click();expect(page.locator('.jp-care-table tbody tr')).to_have_count(1)
   expect(page.locator('.jp-care-table tbody')).to_contain_text('Idris Example')
   page.get_by_label('Care review status').select_option('')
   page.get_by_label('Care classroom').select_option('Room A');expect(page.locator('.jp-care-table tbody tr')).to_have_count(2)
   page.get_by_label('Care attendance').select_option('onsite');expect(page.locator('.jp-care-table tbody tr')).to_have_count(1)
   with page.expect_download() as download:
    page.get_by_role('button',name='Export CSV',exact=True).click()
   saved=out/f'filtered-{engine}-{width}.csv';download.value.save_as(saved)
   text=saved.read_text(encoding='utf-8-sig');assert 'Amira Example' in text and 'Idris Example' not in text and 'Pending Example' not in text
   page.evaluate("window.__printText='';window.__originalPrint=window.print;Window.prototype.print=function(){}")
   # Intercept the isolated frame print to verify exactly what is printed.
   page.add_init_script("window.print=()=>{parent.__printText=document.body.innerText}")
   page.get_by_role('button',name='Print list',exact=True).click()
   page.wait_for_function("window.__printText.includes('Amira Example')")
   assert 'Idris Example' not in page.evaluate('window.__printText')
   page.get_by_label('Care classroom').select_option('');page.get_by_label('Care attendance').select_option('')
   page.get_by_role('button',name='Accommodation',exact=False).filter(has_text='Accommodation').first.click()
   expect(page.locator('.jp-care-table tbody tr')).to_have_count(1)
   expect(page.locator('.jp-care-table tbody')).to_contain_text('Quieter space')
   page.screenshot(path=str(out/f'accommodation-{engine}-{width}.png'),full_page=True)
   assert page.evaluate('document.documentElement.scrollWidth<=innerWidth'), page.evaluate("[document.documentElement.scrollWidth,innerWidth,...[...document.querySelectorAll('body *')].filter(e=>e.getBoundingClientRect().right>innerWidth+1).map(e=>[e.tagName,e.className,e.getBoundingClientRect().right]).slice(0,25)]")
   page.get_by_role('button',name='Allergies',exact=False).first.click()
   page.get_by_label('Search care needs').fill('no match');expect(page.get_by_text('No juniors match these filters')).to_be_visible()
   page.get_by_role('button',name='Clear filters',exact=True).click()
   page.screenshot(path=str(out/f'allergies-{engine}-{width}.png'),full_page=True)
   page.locator('.jp-overview-card').last.click()
   expect(page.get_by_role('heading',name='Find a junior',exact=True)).to_be_visible()
   expect(page.locator('.jp-care-panel')).to_have_count(0)
   page.get_by_role('button',name='Care needs',exact=True).click()
   page.get_by_role('button',name='Open care record for Amira Example').click()
   expect(page.get_by_role('heading',name='Amira Example',exact=False)).to_be_visible()
   # Reload validates scope, default workflow and export restrictions independently.
   state['scoped']=True;page.reload();page.get_by_role('button',name='Care needs',exact=True).click()
   expect(page.locator('.jp-care-table tbody tr')).to_have_count(2)
   expect(page.get_by_text('Idris Example',exact=True)).to_have_count(0)
   state['scoped']=False
   state['export']=False;page.reload();page.get_by_role('button',name='Care needs',exact=True).click()
   expect(page.get_by_role('button',name='Export CSV',exact=True)).to_have_count(0)
   expect(page.get_by_role('button',name='Print list',exact=True)).to_have_count(0)
   state['support']=False;page.reload()
   expect(page.get_by_role('heading',name='Find a junior',exact=True)).to_be_visible()
   expect(page.get_by_role('button',name='Care needs',exact=True)).to_have_count(0)
   page.get_by_label('Find child',exact=True).fill('Amira');expect(page.get_by_role('heading',name='Amira Example',exact=True)).to_be_visible()
   page.get_by_role('button',name='Support desks',exact=False).count()
   assert not errors,errors
   assert not writes,writes
   assert not unknown,unknown
   results.append({'engine':engine,'width':width,'errors':errors,'writes':writes,'passed':True})
   context.close()
  browser.close()
server.shutdown()
(out/'browser-results.json').write_text(json.dumps(results,indent=2))
print(json.dumps(results))
