# Build junior-platform-fixture.mjs with JUNIOR_PREVIEW_STANDALONE=1 first.
# JP_OUTING_QA_DIR points to its parent directory. Synthetic local data only.
from pathlib import Path
import os
from http.server import ThreadingHTTPServer,SimpleHTTPRequestHandler
from functools import partial
from threading import Thread
import json
from playwright.sync_api import sync_playwright,expect
out=Path(os.environ['JP_OUTING_QA_DIR']).resolve()
server=ThreadingHTTPServer(('127.0.0.1',0),partial(SimpleHTTPRequestHandler,directory=str(out/'fixture')));Thread(target=server.serve_forever,daemon=True).start();base='http://127.0.0.1:'+str(server.server_port)
results=[]
with sync_playwright() as pw:
 for engine in ['chromium','webkit']:
  browser=getattr(pw,engine).launch(headless=True)
  for width in [390,1440]:
   ctx=browser.new_context(viewport={'width':width,'height':1050},service_workers='block');page=ctx.new_page();state={'approved':False,'admin':True,'readonly':False,'posts':[]};errors=[];unknown=[];page.on('pageerror',lambda e:errors.append(str(e)))
   def api(route):
    req=route.request;path=req.url.split('/api',1)[1].split('?')[0]
    cfg=dict(enabled=True,role='supervisor',simple_role='admin',permission_schema=2,permissions=['roster','dropoff','pickup','movements','children','messages','support'],can_configure=state['admin'],read_only=state['readonly'],classrooms=['Room A'],classroom_scope='all',staff={},today='2026-12-26',programme_configured=False,guardian_badges_enabled=False)
    q=dict(outing_id='outing-one',outing_name='JP Outing',outing_date='2026-12-26',state='authorized' if state['approved'] else 'payment_review',label='Outing authorized' if state['approved'] else 'Outing · payment review',reason='Payment needs review.',paid=state['approved'],roster_authorized=state['approved'])
    kid=dict(id='a',name='Amina Example',reference='FD-1001',classroom='Room A',age_group='Age 7',location='classroom',allergy=False,accommodation=False,version=1,outing_qualification=q,screening_wristband_assigned=True,convention_admitted=True,started_today=True)
    event=dict(id='junior-qa-event',name='JP Outing QA',junior_program_enabled=True,timezone='America/Chicago',setup_preferences={})
    if req.method=='POST':state['posts'].append((path,req.post_data_json))
    if path=='/events':data=[event]
    elif path=='/events/junior-qa-event':data=event
    elif path.endswith('/config'):data=cfg
    elif path.endswith('/children'):data=[kid]
    elif path.endswith('/children/a'):data={**kid,'contacts':[dict(id='contact-one',name='Guardian Example',guardian_guest_id='parent-one',relationship='parent',phone='+12025550146',sms_consent=True,notify=True,adult_verified=True,pickup_authorized=True)],'history':[],'movements':[],'today':'2026-12-26','screening_profile':{}}
    elif path.endswith('/team/mine'):data={'shifts':[]}
    elif path.endswith('/programme'):data=None
    elif path.endswith('/outing-source/children/a/confirmation'):data=dict(child_id='a',name=kid['name'],reference=kid['reference'],outing_name='JP Outing',outing_date='2026-12-26',source_payment_status='REVIEW: Pending / Paid',fingerprint='a'*64,can_confirm=True)
    elif path.endswith('/outing-source/confirm-child'):
     body=req.post_data_json;assert body['child_id']=='a' and body['payment_confirmed'] and body['note'] and body['fingerprint']=='a'*64
     state['approved']=True;data={'messages_sent':0,'movements_recorded':0}
    elif path.endswith('/message-templates'):data={'can_save':False,'templates':[dict(id='general',audience='parent',title='General update',subject='General message',body='Hello {{child_name}}.')]}
    elif path.endswith('/broadcasts/options'):data={'people':[dict(id='parent-one',name='Guardian Example',children=[kid['name']],email=None,phone='***0146',blockers=dict(email='Missing email',sms=None,whatsapp='Unavailable'))],'whatsapp_templates':[]}
    elif path.endswith('/broadcasts/preview'):
     body=req.post_data_json;assert body['child_id']=='a' and body['recipient_ids']==['parent-one'] and body['channels']==['sms'] and 'payment for {{child_name}}' in body['body']
     data=dict(preview_token='b'*64,delivery_count=1,people_count=1,skipped=[],deliveries=[dict(channel='sms',recipient_name='Guardian Example',recipient='***0146',body=body['body'].replace('{{parent_name}}','Guardian Example').replace('{{child_name}}',kid['name']),subject=body['subject'])])
    elif path.endswith('/broadcasts/send'):
     body=req.post_data_json;assert body['child_id']=='a' and body['confirmed'] and body['preview_token']=='b'*64
     data=dict(delivery_count=1,status='queued')
    elif any(path.endswith('/'+v) for v in ['outings','inventory','notifications','guests','broadcasts/history']):data=[] if not path.endswith('/broadcasts/history') else {'items':[],'next_cursor':None}
    else:unknown.append(path);data=[]
    route.fulfill(json=data)
   page.route('**/api/**',api);page.goto(base+'/?tab=children')
   expect(page.get_by_role('heading',name='Find a junior',exact=True)).to_be_visible()
   def open_child():
    page.get_by_label('Find child',exact=True).fill('FD-1001');page.get_by_role('button',name='Open Amina Example',exact=True).click();expect(page.get_by_role('button',name='Close child record',exact=True)).to_be_visible()
   open_child();page.get_by_role('button',name='Review & confirm payment',exact=True).click()
   form=page.get_by_role('form',name='Confirm outing payment',exact=True);expect(form).to_be_visible()
   submit=page.get_by_role('button',name='Confirm payment & approve outing',exact=True);expect(submit).to_be_disabled()
   form.get_by_role('textbox').fill('Payment receipt verified');expect(submit).to_be_disabled();form.get_by_role('checkbox').check();expect(submit).to_be_enabled()
   page.screenshot(path=str(out/f'review-{engine}-{width}.png'),full_page=True);submit.click()
   expect(page.get_by_role('button',name='Prepare outing confirmation message',exact=True)).to_be_visible()
   assert len(state['posts'])==1 and state['posts'][0][0].endswith('/outing-source/confirm-child')
   page.get_by_role('button',name='Prepare outing confirmation message',exact=True).click()
   expect(page.locator('textarea')).to_have_value(__import__('re').compile('.*payment for.*FD-1001.*'))
   # The prepared message is a draft; consent/recipient checks happen on preview.
   assert len(state['posts'])==1
   page.get_by_role('button',name='Review recipients & channels',exact=True).click()
   expect(page.get_by_text('Guardian Example',exact=True).last).to_be_visible()
   page.screenshot(path=str(out/f'message-{engine}-{width}.png'),full_page=True)
   send=page.get_by_role('button',name=__import__('re').compile('^Send 1'))
   expect(send).to_be_enabled();send.click()
   expect(page.get_by_text(__import__('re').compile('1 deliveries queued'))).to_be_visible()
   assert [p[0].split('/junior')[-1] for p in state['posts']]==['/outing-source/confirm-child','/broadcasts/preview','/broadcasts/send']
   state['approved']=False;state['admin']=False;page.reload();open_child();expect(page.get_by_role('button',name='Review & confirm payment',exact=True)).to_have_count(0)
   state['admin']=True;state['readonly']=True;page.reload();open_child();expect(page.get_by_role('button',name='Review & confirm payment',exact=True)).to_be_disabled()
   assert not errors,errors
   assert not unknown,unknown
   results.append(dict(engine=engine,width=width,passed=True,confirmation_requests=1,message_requests=1,custody_writes=0,errors=0))
   ctx.close()
  browser.close()
server.shutdown();(out/'browser-results.json').write_text(json.dumps(results,indent=2));print(json.dumps(results))
