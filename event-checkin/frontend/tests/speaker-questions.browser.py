"""Actual guest question form and organizer inbox; isolated APIs, no live writes."""
from pathlib import Path
from http.server import ThreadingHTTPServer,SimpleHTTPRequestHandler
from urllib.parse import urlparse,parse_qs
import os,json,subprocess,tempfile,threading
from playwright.sync_api import sync_playwright,expect
ROOT=Path(os.environ.get('FESTIO_FRONTEND',Path(__file__).resolve().parents[1]));OUT=Path(os.environ.get('FESTIO_APP_ARTIFACTS','/tmp/speaker-questions-ui'));OUT.mkdir(parents=True,exist_ok=True)
with tempfile.TemporaryDirectory() as temp:
 build=Path(temp)
 entry='''import React from 'react';import {createRoot} from 'react-dom/client';import Questions from './src/components/guesthub/SpeakerQuestions.jsx';import Inbox from './src/components/SpeakerQuestionInbox.jsx';import './src/components/guesthub/EventApp.css';import './src/pages/redesign/RedesignShell.css';import './src/pages/AddonsRedesignPage.css';const speakers=[{id:'speaker1',name:'Test speaker'}];createRoot(document.getElementById('root')).render(<><div className="fh-event-app" style={{padding:20}}><Questions event={{id:'demo',speaker_enabled:true,speaker_token:'speakers'}} token="private-pass" guestName="Demo Guest"/></div><Inbox eventId="demo" speakers={speakers}/></>);'''
 script="import {build} from 'esbuild';await build({stdin:{contents:"+json.dumps(entry)+",resolveDir:process.cwd(),loader:'jsx'},bundle:true,jsx:'automatic',outfile:process.argv[1],define:{'import.meta.env':JSON.stringify({VITE_FIREBASE_API_KEY:'fixture-key',VITE_FIREBASE_PROJECT_ID:'fixture-project'}),'process.env.NODE_ENV':'\"production\"'},loader:{'.css':'css'}})"
 subprocess.run([os.environ.get('FESTIO_NODE','/tmp/node-v22.16.0-linux-x64/bin/node'),'--input-type=module','-e',script,str(build/'app.js')],cwd=ROOT,check=True)
 (build/'index.html').write_text('<!doctype html><meta name="viewport" content="width=device-width,initial-scale=1"><link rel="stylesheet" href="app.css"><div id="root"></div><script src="app.js"></script>')
 class H(SimpleHTTPRequestHandler):
  def __init__(self,*a,**kw):super().__init__(*a,directory=temp,**kw)
  def log_message(self,*a):pass
 server=ThreadingHTTPServer(('127.0.0.1',0),H);threading.Thread(target=server.serve_forever,daemon=True).start()
 checks=[]
 with sync_playwright() as p:
  for engine in [p.chromium,p.webkit]:
   for width in [1440,390]:
    rows=[];attempts=[];fail=[True];errors=[]
    def intercept(r):
     u=urlparse(r.request.url);query=parse_qs(u.query);method=r.request.method
     if u.path=='/api/speakers/speakers':return r.fulfill(json={'speakers':[{'id':'speaker1','name':'Test speaker'}]})
     if method=='POST':
      data=r.request.post_data_json;attempts.append(data)
      if fail[0]:fail[0]=False;return r.fulfill(status=503,json={'detail':'Temporarily unavailable. Please retry.'})
      row=dict(id=str(len(rows)+1),speaker_id=data['speaker_id'],speaker_name='Test speaker' if data['speaker_id'] else None,anonymous=data['anonymous'],submitted_name=None if data['anonymous'] else 'Demo Guest',body=data['body'],status='new',created_at='2026-12-14T14:00:00');rows.insert(0,row);return r.fulfill(status=201,json={'id':row['id'],'status':'received'})
     if method=='PATCH':
      row=next(x for x in rows if x['id']==u.path.split('/')[-1]);row.update(r.request.post_data_json);return r.fulfill(json=row)
     if u.path.endswith('/questions'):
      found=[x for x in rows if (not query.get('status') or x['status']==query['status'][0]) and (not query.get('search') or query['search'][0].lower() in x['body'].lower()) and (not query.get('speaker_id') or x['speaker_id']==query['speaker_id'][0] or query['speaker_id'][0]=='any' and not x['speaker_id'])]
      return r.fulfill(json={'items':found,'total':len(found)})
     return r.fulfill(json={})
    b=engine.launch();page=b.new_page(viewport={'width':width,'height':1000},service_workers='block');page.route('**/api/**',intercept);page.on('pageerror',lambda e:errors.append(str(e)))
    page.goto(f'http://127.0.0.1:{server.server_port}/');page.get_by_role('button',name='Ask the speakers',exact=True).click()
    expect(page.get_by_role('radio',name='Send anonymously',exact=True)).to_be_checked()
    page.get_by_label('Who is your question for?').select_option('speaker1');page.get_by_role('textbox',name='Your question',exact=True).fill('How do we prepare for marriage?')
    page.get_by_role('button',name='Send question',exact=True).click();expect(page.get_by_role('alert')).to_contain_text('Temporarily unavailable')
    expect(page.get_by_role('textbox',name='Your question',exact=True)).to_have_value('How do we prepare for marriage?')
    page.get_by_role('button',name='Send question',exact=True).click();expect(page.get_by_role('heading',name='Question received')).to_be_visible()
    assert attempts[0]['request_id']==attempts[1]['request_id']
    page.get_by_role('button',name='Refresh questions').click();expect(page.locator('.speaker-inbox-question')).to_have_count(1);expect(page.locator('.speaker-inbox-question')).to_contain_text('Anonymous')
    page.get_by_role('combobox',name='Question status',exact=True).select_option('reviewed');expect(page.get_by_role('combobox',name='Question status',exact=True)).to_have_value('reviewed')
    page.get_by_role('button',name='Ask another question',exact=False).click();page.get_by_role('radio',name='Include my name',exact=False).check();page.get_by_role('textbox',name='Your question',exact=True).fill('A named question');page.get_by_role('button',name='Send question',exact=True).click();expect(page.get_by_role('heading',name='Question received')).to_be_visible()
    page.get_by_role('button',name='Refresh questions').click();expect(page.locator('.speaker-inbox-question')).to_have_count(2);expect(page.locator('.speaker-inbox-question').first).to_contain_text('Demo Guest')
    page.get_by_role('combobox',name='Review status',exact=True).select_option('reviewed');expect(page.locator('.speaker-inbox-question')).to_have_count(1)
    page.get_by_role('combobox',name='Review status',exact=True).select_option('');page.get_by_label('Search questions').fill('named');expect(page.locator('.speaker-inbox-question')).to_have_count(1);expect(page.locator('.speaker-inbox-question')).to_contain_text('A named question')
    assert not errors,errors;assert page.evaluate('document.documentElement.scrollWidth<=innerWidth')
    page.screenshot(path=str(OUT/f'{engine.name}-{width}.png'),full_page=True);checks.append(f'{engine.name}-{width}');print('Guest submission and organizer inbox verified',engine.name,width,flush=True);b.close()
 server.shutdown();(OUT/'validation.json').write_text(json.dumps({'checks':checks},indent=2))
