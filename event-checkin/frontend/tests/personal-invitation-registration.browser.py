"""A personal invite must collect RSVP before GuestHub; isolated API writes."""
from pathlib import Path
from http.server import ThreadingHTTPServer,SimpleHTTPRequestHandler
import copy,json,os,threading
from playwright.sync_api import sync_playwright,expect
BUILD=Path(os.environ['FESTIO_APP_BUILD']);OUT=Path(os.environ.get('FESTIO_APP_ARTIFACTS','/tmp/personal-invite'));OUT.mkdir(parents=True,exist_ok=True)
event={'id':'fixture-event','name':'Readiness Lab test','event_date':'2027-01-02T15:00:00','event_end_date':'2027-01-02T23:30:00','timezone':'America/Chicago','venue_name':'Test venue','rsvp_enabled':True,'experience_enabled':True,'rsvp_token':'fixture-share','invite_mode':'closed','rsvp_landing_layout':'welcome','guest_hub_layout':'app','rsvp_collect_phone':True,'questions':[{'id':'why','question':'What do you hope to learn?','question_type':'text','is_required':True,'sort_order':1}]}
guest={'id':'fixture-guest','name':'Demo Guest','first_name':'Demo','last_name':'Guest','phone':'+13335550123','qr_token':'fixture-pass','rsvp_status':'invited'}
theme={'colors':{'primary':'#183f32','accent':'#d9ae62','background':'#fff6df','surface':'#fffaf0','text':'#183f32'},'page_config':{'readinessFlyer':True},'wording':{},'layout':{},'envelope_config':{'enabled':False}}
class H(SimpleHTTPRequestHandler):
 def __init__(self,*a,**kw):super().__init__(*a,directory=str(BUILD),**kw)
 def do_GET(self):
  if not (BUILD/self.path.split('?')[0].lstrip('/')).is_file():self.path='/index.html'
  super().do_GET()
 def log_message(self,*a):pass
s=ThreadingHTTPServer(('127.0.0.1',0),H);threading.Thread(target=s.serve_forever,daemon=True).start();base=f'http://127.0.0.1:{s.server_port}';checks=[];errors=[]
with sync_playwright() as p:
 for engine in [p.chromium,p.webkit]:
  for width in [1440,390]:
   b=engine.launch();page=b.new_page(viewport={'width':width,'height':950},service_workers='block');page.on('pageerror',lambda e:errors.append(str(e)));state={'guest':copy.deepcopy(guest),'submissions':[]}
   def route(r):
    u=r.request.url
    if r.request.method=='POST':
     assert u.endswith('/api/invite/token/personal-fixture/rsvp'),u
     state['submissions'].append(r.request.post_data_json);state['guest']['rsvp_status']='confirmed';return r.fulfill(json={**state['guest'],'event_id':event['id'],'event_name':event['name']})
    if '/public-theme' in u:return r.fulfill(json=theme)
    if '/ticketing/' in u:return r.fulfill(json={'enabled':False,'tickets':[]})
    if '/api/invite/token/' in u:return r.fulfill(json={'event':event,'guest':state['guest'],'already_responded':state['guest']['rsvp_status']=='confirmed','deadline_passed':False})
    if '/guest-hub' in u:return r.fulfill(json={'guest':state['guest'],'party':[state['guest']],'capabilities':{},'announcements':[],'direct_messages':[],'chat_messages':[]})
    if '/app-party' in u:return r.fulfill(json={'viewer_id':guest['id'],'members':[{**state['guest'],'is_self':True}]})
    if '/experience/me/feedback' in u:return r.fulfill(json={'forms':[]})
    if '/experience/me' in u:return r.fulfill(json={'experience_enabled':True,'steps':[],'next_steps':[],'consent':{'required':False},'program':{'enabled':True,'days':[],'current_segments':[],'next_segments':[]}})
    if '/push/config' in u:return r.fulfill(json={'enabled':False})
    return r.fulfill(json={})
   page.route('**/api/**',route);page.add_init_script('localStorage.setItem("eqr_rsvp:fixture-share",JSON.stringify({rsvp_status:"confirmed",qr_token:"another-guest-pass"}))')
   for hash in ['', '#/home', '#/rsvp/register']:
    page.goto(base+'/r/personal-fixture'+hash,wait_until='domcontentloaded');expect(page.get_by_role('button',name='Confirm My RSVP',exact=True)).to_be_visible();assert page.locator('.fh-event-app').count()==0
    expect(page.get_by_placeholder('Jane',exact=True)).to_have_value('Demo');expect(page.get_by_placeholder('Smith',exact=True)).to_have_value('Guest');expect(page.locator('input[type=tel]')).to_have_value('+13335550123');assert page.evaluate('document.documentElement.scrollWidth<=innerWidth')
   page.screenshot(path=str(OUT/f'form-{engine.name}-{width}.png'),full_page=True)
   page.get_by_placeholder('Your answer',exact=True).fill('Communication and readiness');page.get_by_role('button',name='Confirm My RSVP',exact=True).click();expect(page.locator('.fh-event-app')).to_be_visible();assert len(state['submissions'])==1;assert state['submissions'][0]['answers']=={'why':'Communication and readiness'}
   page.reload();expect(page.locator('.fh-event-app')).to_be_visible();assert page.get_by_role('button',name='Confirm My RSVP',exact=True).count()==0
   checks.append(f'{engine.name}-{width}');print('Personal registration, mock confirmation and returning GuestHub verified',engine.name,width,flush=True);b.close()
s.shutdown();assert not errors,errors;(OUT/'validation.json').write_text(json.dumps({'checks':checks,'errors':errors},indent=2))
