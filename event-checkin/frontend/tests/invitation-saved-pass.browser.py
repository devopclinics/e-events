"""Public registration and cached pass recovery; isolated API, no outbound sends."""
from pathlib import Path
from http.server import ThreadingHTTPServer,SimpleHTTPRequestHandler
import copy,json,os,threading
from playwright.sync_api import sync_playwright,expect
BUILD=Path(os.environ['FESTIO_APP_BUILD']);OUT=Path(os.environ.get('FESTIO_APP_ARTIFACTS','/tmp/invitation-saved-pass'));OUT.mkdir(parents=True,exist_ok=True)
event={'id':'fixture-event','name':'Readiness Lab test','event_date':'2027-01-02T15:00:00','event_end_date':'2027-01-02T23:30:00','timezone':'America/Chicago','venue_name':'Test venue','rsvp_enabled':True,'rsvp_token':'fixture-share','invite_mode':'closed','rsvp_landing_layout':'welcome','guest_hub_layout':'app','registration_profile':'adult_learning','rsvp_collect_phone':True,'rsvp_collect_email':True,'questions':[]}
theme={'colors':{'primary':'#183f32','accent':'#d9ae62','background':'#fff6df','surface':'#fffaf0','text':'#183f32'},'page_config':{'readinessFlyer':True,'hostName':'Masjid-ul-Mumineen'},'wording':{},'layout':{},'envelope_config':{'enabled':False}}
stored=json.dumps({'rsvp_status':'confirmed','qr_token':'expired-browser-pass','first_name':'Older registration'})
class H(SimpleHTTPRequestHandler):
 def __init__(self,*a,**kw):super().__init__(*a,directory=str(BUILD),**kw)
 def do_GET(self):
  if not (BUILD/self.path.split('?')[0].lstrip('/')).is_file():self.path='/index.html'
  super().do_GET()
 def log_message(self,*a):pass
s=ThreadingHTTPServer(('127.0.0.1',0),H);threading.Thread(target=s.serve_forever,daemon=True).start();base=f'http://127.0.0.1:{s.server_port}';errors=[];checks=[]
with sync_playwright() as p:
 for engine in [p.chromium,p.webkit]:
  for width in [1440,390]:
   browser=engine.launch();page=browser.new_page(viewport={'width':width,'height':950},service_workers='block');page.on('pageerror',lambda e:errors.append(str(e)));submissions=[]
   def route(r):
    u=r.request.url
    if r.request.method=='POST':
     assert u.endswith('/api/invite/fixture-event/invitation-access'),u
     submissions.append(r.request.post_data_json);return r.fulfill(status=202,json={'message':'If this contact is on the list, your link will be sent there.'})
    if '/public-theme' in u:return r.fulfill(json=copy.deepcopy(theme))
    if '/api/invite/' in u:return r.fulfill(json=copy.deepcopy(event))
    if '/ticketing/' in u:return r.fulfill(json={'enabled':False,'tickets':[]})
    return r.fulfill(status=403,json={'detail':'Personal access unavailable'})
   page.route('**/api/**',route)
   page.add_init_script('localStorage.setItem("eqr_rsvp:fixture-share",'+json.dumps(stored)+')')
   page.goto(base+'/rsvp/fixture-share#/rsvp/register',wait_until='domcontentloaded')
   field=page.get_by_label('Invited phone number or email',exact=True);expect(field).to_be_visible()
   assert page.get_by_text('Open your personal GuestHub',exact=True).count()==0
   expect(page.get_by_text('Masjid-ul-Mumineen presents',exact=True)).to_be_visible()
   assert page.locator('.rw-topbar').evaluate('(e)=>getComputedStyle(e).backgroundColor')=='rgb(165, 47, 38)'
   assert page.locator('.rw-footer').evaluate('(e)=>getComputedStyle(e).backgroundColor')=='rgb(24, 63, 50)'
   assert page.evaluate('document.documentElement.scrollWidth<=innerWidth')
   field.fill('+18327941707');page.get_by_role('button',name='Send my registration link',exact=True).click();expect(page.get_by_role('status')).to_contain_text('on the list')
   assert submissions==[{'contact':'+18327941707'}]
   assert page.get_by_role('status').locator('h3').evaluate('(e)=>parseInt(getComputedStyle(e).fontWeight)') >= 800
   assert page.get_by_role('status').locator('h3').evaluate('(e)=>parseInt(getComputedStyle(e).fontSize)') >= 24
   page.screenshot(path=str(OUT/f'confirmation-{engine.name}-{width}.png'),full_page=True)
   page.goto(base+'/rsvp/fixture-share',wait_until='domcontentloaded')
   recovery=page.get_by_role('link',name='Find your invitation by phone or email',exact=True);expect(recovery).to_be_visible()
   recovery.click();expect(page.get_by_label('Invited phone number or email',exact=True)).to_be_visible()
   assert page.evaluate('localStorage.getItem("eqr_rsvp:fixture-share")')==stored
   page.screenshot(path=str(OUT/f'{engine.name}-{width}.png'),full_page=True)
   checks.append(f'{engine.name}-{width}');browser.close()
s.shutdown();assert not errors,errors;(OUT/'validation.json').write_text(json.dumps({'checks':checks,'errors':errors},indent=2));print(json.dumps({'passed':len(checks),'errors':errors}))
