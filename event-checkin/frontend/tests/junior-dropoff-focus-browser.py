"""Real JP page with synthetic next-day state; never uses production APIs."""
from pathlib import Path
from http.server import ThreadingHTTPServer,SimpleHTTPRequestHandler
from functools import partial
from threading import Thread
import json,os
from playwright.sync_api import sync_playwright,expect
out=Path(os.environ['JP_DROPOFF_QA_DIR']).resolve();server=ThreadingHTTPServer(('127.0.0.1',0),partial(SimpleHTTPRequestHandler,directory=str(out/'fixture')));Thread(target=server.serve_forever,daemon=True).start();base='http://127.0.0.1:'+str(server.server_port);results=[]
with sync_playwright() as pw:
 for engine in ['chromium','webkit']:
  browser=getattr(pw,engine).launch(headless=True)
  for width in [390,1440]:
   context=browser.new_context(viewport={'width':width,'height':1000},service_workers='block');page=context.new_page();errors=[];unknown=[];state={'dropped':False,'readonly':False,'posts':[]}
   page.on('pageerror',lambda e:errors.append(str(e)))
   def api(route):
    req=route.request;path=req.url.split('/api',1)[1].split('?')[0]
    cfg=dict(enabled=True,role='supervisor',permission_schema=2,permissions=['roster','dropoff','pickup','movements','children','messages','support'],can_configure=True,read_only=state['readonly'],classrooms=['Room A'],classroom_scope='all',staff={},today='2026-12-27',dropoff_start_date='2026-12-25',returning_dropoff_enabled=True,programme_configured=False,guardian_badges_enabled=False)
    q=dict(outing_id='yesterday',outing_name='JP Outing',outing_date='2026-12-26',state='authorized',label='Outing authorized',reason='Paid and approved.',paid=True,roster_authorized=True)
    kid=dict(id='a',name='Amina Example',reference='FD-1001',classroom='Room A',age_group='Age 7',location='classroom' if state['dropped'] else 'not_arrived',allergy=False,accommodation=False,version=2 if state['dropped'] else 1,outing_qualification=q,screening_wristband_assigned=True,convention_admitted=True,started_today=state['dropped'],today='2026-12-27',programme_date='2026-12-27' if state['dropped'] else '2026-12-26',prior_day_unresolved=False)
    event=dict(id='junior-qa-event',name='JP Drop-off QA',junior_program_enabled=True,timezone='America/Indiana/Indianapolis',setup_preferences={})
    if req.method=='POST':
     state['posts'].append((path,req.post_data_json));assert path.endswith('/children/a/actions')
     body=req.post_data_json;assert body['action']=='dropoff' and body['programme_date']=='2026-12-27' and body['outing_id'] is None and body['reuse_previous_screening'] and body['identity_checked']
     assert not state['readonly'];state['dropped']=True;data={**kid,'location':'classroom','version':2}
    elif path=='/events':data=[event]
    elif path=='/events/junior-qa-event':data=event
    elif path.endswith('/config'):data=cfg
    elif path.endswith('/children'):data=[kid]
    elif path.endswith('/children/a'):data={**kid,'contacts':[dict(id='contact',name='Guardian Example',guardian_guest_id='parent-one',relationship='parent',phone='+12025550146',sms_consent=True,notify=True,adult_verified=True,pickup_authorized=True)],'history':[],'today':'2026-12-27','screening_profile':{},'returning_dropoff':{'available':not state['dropped'],'guardian':{'name':'Guardian Example'},'previous_day':'2026-12-26','allergy':False,'accommodation':False,'required_bands':1,'token':'qa-returning'}}
    elif path.endswith('/team/mine'):data={'shifts':[]}
    elif path.endswith('/programme'):data=None
    elif any(path.endswith('/'+v) for v in ['outings','inventory','notifications','guests']):data=[]
    else:unknown.append(path);data=[]
    route.fulfill(json=data)
   page.route('**/api/**',api);page.goto(base+'/?tab=children');expect(page.get_by_role('heading',name='Find a junior',exact=True)).to_be_visible()
   expect(page.get_by_label('Outing status',exact=True)).to_have_count(0)
   def open_child():
    page.get_by_label('Find child',exact=True).fill('FD-1001');expect(page.locator('.jp-child-card .jp-outing-qualification')).to_have_count(0);page.get_by_role('button',name='Open Amina Example',exact=True).click()
    expect(page.get_by_role('button',name='Close child record',exact=True)).to_be_visible()
   open_child();panel=page.get_by_role('region',name='Child record',exact=True)
   expect(panel.get_by_role('heading',name='Record drop-off',exact=True)).to_be_visible();expect(panel.locator('.jp-outing-detail')).to_have_count(0);expect(page.get_by_role('button',name='Prepare outing confirmation message',exact=True)).to_have_count(0);expect(page.get_by_role('button',name='Review & confirm payment',exact=True)).to_have_count(0)
   assert panel.evaluate("p=>p.querySelector('.jp-next-action').compareDocumentPosition(p.querySelector('.jp-day-status'))&Node.DOCUMENT_POSITION_FOLLOWING")
   page.screenshot(path=str(out/f'dropoff-{engine}-{width}.png'),full_page=True)
   assert state['posts']==[]
   page.get_by_role('button',name='Confirm drop-off',exact=True).click();expect(page.get_by_role('button',name='Confirm verified pickup',exact=True)).to_be_visible();assert len(state['posts'])==1
   expect(panel.get_by_text('Today’s JP drop-off is recorded.',exact=False)).to_be_visible()
   state['dropped']=False;state['readonly']=True;page.reload();open_child();expect(page.locator('.jp-movement-form > button.jp-primary')).to_be_disabled()
   assert len(state['posts'])==1 and not errors and not unknown,(errors,unknown)
   assert page.evaluate('document.documentElement.scrollWidth<=innerWidth')
   results.append({'engine':engine,'width':width,'dropoff_first':True,'outing_panel_badges_filters_removed':True,'synthetic_dropoff_saved':True,'pickup_flow_preserved':True,'readonly_preserved':True,'outing_or_message_writes':0,'errors':0})
   context.close()
  browser.close()
server.shutdown();(out/'browser-results.json').write_text(json.dumps(results,indent=2));print(json.dumps(results))
