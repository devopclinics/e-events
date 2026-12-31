import uuid
from datetime import datetime,timedelta,timezone
import jwt
import pytest
from sqlalchemy import select,func
from conftest import _Session
from app.models import Event,Guest,GuestSpeaker,SpeakerQuestion,LiveAccessLink
from app.config import settings

async def prepare(ctx,monkeypatch):
 ctx.login(ctx.ids['user_a']);monkeypatch.setattr(settings,'engagement_internal_token','test-live-key-for-workspace-32bytes-minimum')
 async with _Session() as db:
  e=await db.get(Event,ctx.ids['event_a']);e.status='active';e.engagement_enabled=True;e.speaker_enabled=True;e.is_paid=True
  a=GuestSpeaker(event_id=e.id,name='Speaker A',is_active=True);b=GuestSpeaker(event_id=e.id,name='Speaker B',is_active=True)
  db.add_all([a,b]);await db.commit();return a.id,b.id

async def parent_link(ctx):
 r=await ctx.client.post(f"/api/events/{ctx.ids['event_a']}/live/parent-question-link",json={});assert r.status_code==200,r.text
 return r.json()['url'].rsplit('/',1)[1]

def payload(speaker=None):return {'request_id':str(uuid.uuid4()),'body':'How do we support our children?','speaker_id':speaker}

@pytest.mark.asyncio
async def test_parent_anonymous_submission_does_not_create_guest_and_retries(ctx,monkeypatch):
 a,b=await prepare(ctx,monkeypatch);code=await parent_link(ctx)
 async with _Session() as db:before=await db.scalar(select(func.count()).select_from(Guest))
 info=await ctx.client.get('/api/live/questions/'+code);assert info.status_code==200,info.text
 assert [s['id'] for s in info.json()['speakers']]==[a,b]
 data=payload(a);r=await ctx.client.post('/api/live/questions/'+code,json=data);assert r.status_code==201,r.text
 assert (await ctx.client.post('/api/live/questions/'+code,json=data)).json()['id']==r.json()['id']
 async with _Session() as db:
  row=await db.get(SpeakerQuestion,r.json()['id']);assert row.anonymous and row.guest_id is None and row.submitted_name is None
  assert row.speaker_id==a and row.speaker_name=='Speaker A'
  assert before==await db.scalar(select(func.count()).select_from(Guest))
 assert (await ctx.client.post('/api/live/questions/'+code,json={**data,'body':'Changed'})).status_code==409
 assert (await ctx.client.post('/api/live/questions/'+code,json=payload('not-this-event'))).status_code==422
 assert (await ctx.client.post('/api/live/questions/'+code,json=payload())).status_code==201

@pytest.mark.asyncio
async def test_expired_parent_link_and_wrong_role(ctx,monkeypatch):
 await prepare(ctx,monkeypatch);code=await parent_link(ctx)
 assert (await ctx.client.get('/api/events/live/share/'+code)).status_code in (404,410)
 async with _Session() as db:
  link=await db.get(LiveAccessLink,code);link.expires_at=datetime.now(timezone.utc)-timedelta(seconds=1);await db.commit()
 assert (await ctx.client.get('/api/live/questions/'+code)).status_code==410
 assert (await ctx.client.post('/api/live/questions/'+code,json=payload())).status_code==410

@pytest.mark.asyncio
async def test_speaker_team_link_only_reads_its_named_questions(ctx,monkeypatch):
 a,b=await prepare(ctx,monkeypatch);code=await parent_link(ctx)
 for speaker in [a,b,None]:assert (await ctx.client.post('/api/live/questions/'+code,json=payload(speaker))).status_code==201
 r=await ctx.client.post(f"/api/events/{ctx.ids['event_a']}/live/share-link",json={'role':'speaker','speaker_ids':[a],'activity_ids':['activity-a'],'hours':12})
 assert r.status_code==200,r.text
 share=r.json();claims=jwt.decode(share['token'],'test-live-key-for-workspace-32bytes-minimum',algorithms=['HS256'],audience='engagement',issuer='guesthub')
 assert claims['identity_kind']=='speaker' and claims['allowed_speaker_ids']==[a]
 questions=await ctx.client.get('/api/events/live/share/'+share['code']+'/speaker-questions')
 assert questions.status_code==200,questions.text
 assert len(questions.json()['items'])==1 and questions.json()['items'][0]['speaker_id']==a
 qid=questions.json()['items'][0]['id']
 assert (await ctx.client.patch(f"/api/events/live/share/{share['code']}/speaker-questions/{qid}",json={'status':'reviewed'})).status_code==403

@pytest.mark.asyncio
async def test_question_can_be_shown_without_review_and_keeps_event_scope(ctx,monkeypatch):
 a,b=await prepare(ctx,monkeypatch);code=await parent_link(ctx)
 r=await ctx.client.post('/api/live/questions/'+code,json=payload(a));qid=r.json()['id']
 path=f"/api/events/{ctx.ids['event_a']}/live/speaker-questions/{qid}/display-token"
 assert (await ctx.client.post(path,json={'action':'show'})).status_code==200
 r=await ctx.client.post(f"/api/events/{ctx.ids['event_a']}/live/share-link",json={'role':'moderator','hours':4});share=r.json()['code']
 reviewed=await ctx.client.patch(f'/api/events/live/share/{share}/speaker-questions/{qid}',json={'status':'reviewed'});assert reviewed.status_code==200,reviewed.text
 proof=await ctx.client.post(f'/api/events/live/share/{share}/speaker-questions/{qid}/display-token',json={'action':'show'});assert proof.status_code==200,proof.text
 data=jwt.decode(proof.json()['token'],'test-live-key-for-workspace-32bytes-minimum',algorithms=['HS256'],audience='engagement-question',issuer='guesthub')
 assert data['speaker']=='Speaker A' and data['text']=='How do we support our children?'
 assert not any(k in data for k in ['guest_id','name','email','phone'])
 ctx.login(ctx.ids['user_b'])
 assert (await ctx.client.post(path,json={'action':'show'})).status_code in (403,404)

@pytest.mark.asyncio
async def test_parent_link_stays_available_after_event_until_expiry(ctx,monkeypatch):
 await prepare(ctx,monkeypatch);code=await parent_link(ctx)
 async with _Session() as db:
  e=await db.get(Event,ctx.ids['event_a']);e.status='ended';await db.commit()
 assert (await ctx.client.get('/api/live/questions/'+code)).status_code==200
 assert (await ctx.client.post('/api/live/questions/'+code,json=payload())).status_code==201
 async with _Session() as db:
  e=await db.get(Event,ctx.ids['event_a']);e.cancelled=True;await db.commit()
 assert (await ctx.client.get('/api/live/questions/'+code)).status_code==404

@pytest.mark.asyncio
async def test_parent_name_is_optional_and_only_stored_on_explicit_choice(ctx,monkeypatch):
 a,b=await prepare(ctx,monkeypatch);code=await parent_link(ctx)
 anonymous={**payload(a),'submitted_name':'Must not be retained'}
 r=await ctx.client.post('/api/live/questions/'+code,json=anonymous);assert r.status_code==201,r.text
 async with _Session() as db:
  row=await db.get(SpeakerQuestion,r.json()['id']);assert row.anonymous and row.submitted_name is None
 named={**payload(b),'anonymous':False,'submitted_name':'  Amina  '}
 r=await ctx.client.post('/api/live/questions/'+code,json=named);assert r.status_code==201,r.text
 async with _Session() as db:
  row=await db.get(SpeakerQuestion,r.json()['id']);assert not row.anonymous and row.submitted_name=='Amina' and row.guest_id is None
 assert (await ctx.client.post('/api/live/questions/'+code,json=named)).json()['id']==r.json()['id']
 assert (await ctx.client.post('/api/live/questions/'+code,json={**named,'submitted_name':'Another name'})).status_code==409
 assert (await ctx.client.post('/api/live/questions/'+code,json={**payload(),'anonymous':False,'submitted_name':' '})).status_code==422

@pytest.mark.asyncio
async def test_parent_choices_do_not_include_moderators_or_facilitators(ctx,monkeypatch):
 a,b=await prepare(ctx,monkeypatch);code=await parent_link(ctx)
 async with _Session() as db:
  mod=GuestSpeaker(event_id=ctx.ids['event_a'],name='Do not include',title='Moderator / Facilitator',is_active=True);db.add(mod);await db.commit();mid=mod.id
 info=await ctx.client.get('/api/live/questions/'+code)
 assert {s['id'] for s in info.json()['speakers']}=={a,b}
 assert (await ctx.client.post('/api/live/questions/'+code,json=payload(mid))).status_code==422

@pytest.mark.asyncio
async def test_speaker_can_answer_own_questions_without_review_but_not_another_speaker(ctx,monkeypatch):
 a,b=await prepare(ctx,monkeypatch);parent=await parent_link(ctx)
 own=await ctx.client.post('/api/live/questions/'+parent,json=payload(a));other=await ctx.client.post('/api/live/questions/'+parent,json=payload(b))
 share=await ctx.client.post(f"/api/events/{ctx.ids['event_a']}/live/share-link",json={'role':'speaker','speaker_ids':[a],'hours':12});code=share.json()['code']
 root=f'/api/events/live/share/{code}/speaker-questions/'
 assert (await ctx.client.patch(root+own.json()['id'],json={'status':'answered'})).status_code==200
 assert (await ctx.client.patch(root+own.json()['id'],json={'status':'new'})).status_code==200
 assert (await ctx.client.patch(root+other.json()['id'],json={'status':'answered'})).status_code==403
 proof=await ctx.client.post(root+own.json()['id']+'/display-token',json={'action':'show'});assert proof.status_code==200,proof.text
 claims=jwt.decode(proof.json()['token'],'test-live-key-for-workspace-32bytes-minimum',algorithms=['HS256'],audience='engagement-question',issuer='guesthub')
 assert claims['operator_subject'].startswith('share:speaker:')
 assert (await ctx.client.post(root+other.json()['id']+'/display-token',json={'action':'show'})).status_code==404

@pytest.mark.asyncio
async def test_scoped_question_pagination_keeps_every_question_accessible(ctx,monkeypatch):
 a,b=await prepare(ctx,monkeypatch);parent=await parent_link(ctx)
 for i in range(3):
  assert (await ctx.client.post('/api/live/questions/'+parent,json={**payload(a),'body':f'Question {i}'})).status_code==201
 share=await ctx.client.post(f"/api/events/{ctx.ids['event_a']}/live/share-link",json={'role':'speaker','speaker_ids':[a],'hours':12});code=share.json()['code']
 seen=[]
 for offset in range(3):
  page=await ctx.client.get(f'/api/events/live/share/{code}/speaker-questions?offset={offset}&limit=1');assert page.status_code==200,page.text
  assert page.json()['total']==3;seen.extend(row['body'] for row in page.json()['items'])
 assert seen==['Question 0','Question 1','Question 2']

@pytest.mark.asyncio
async def test_parent_recipient_selection_is_saved_filtered_and_displayed(ctx,monkeypatch):
 a,b=await prepare(ctx,monkeypatch);code=await parent_link(ctx)
 share=(await ctx.client.post(f"/api/events/{ctx.ids['event_a']}/live/share-link",json={'role':'presenter','hours':12})).json()['code']
 speaker_share=(await ctx.client.post(f"/api/events/{ctx.ids['event_a']}/live/share-link",json={'role':'speaker','speaker_ids':[a],'hours':12})).json()['code']
 for recipient,label in [('speakers','All speakers'),('participants','Participants'),('event_team','Event team')]:
  data={**payload(),'recipient_type':recipient}
  result=await ctx.client.post('/api/live/questions/'+code,json=data);assert result.status_code==201,result.text
  qid=result.json()['id']
  assert (await ctx.client.post('/api/live/questions/'+code,json=data)).json()['id']==qid
  changed='event_team' if recipient!='event_team' else 'participants'
  assert (await ctx.client.post('/api/live/questions/'+code,json={**data,'recipient_type':changed})).status_code==409
  async with _Session() as db:
   row=await db.get(SpeakerQuestion,qid);assert row.recipient_type==recipient and row.speaker_id is None and row.anonymous and row.guest_id is None
  selected='general' if recipient=='speakers' else recipient
  queue=await ctx.client.get(f'/api/events/live/share/{share}/speaker-questions',params={'speaker_id':selected})
  assert queue.status_code==200 and [q['id'] for q in queue.json()['items']]==[qid]
  assert queue.json()['items'][0]['recipient_type']==recipient
  admin_queue=await ctx.client.get(f"/api/events/{ctx.ids['event_a']}/speakers/questions",params={'speaker_id':'any' if recipient=='speakers' else recipient})
  assert admin_queue.status_code==200 and [q['id'] for q in admin_queue.json()['items']]==[qid]
  proof=await ctx.client.post(f'/api/events/live/share/{share}/speaker-questions/{qid}/display-token',json={})
  claims=jwt.decode(proof.json()['token'],'test-live-key-for-workspace-32bytes-minimum',algorithms=['HS256'],audience='engagement-question',issuer='guesthub')
  assert claims['recipient_label']==label
  scoped=await ctx.client.get(f'/api/events/live/share/{speaker_share}/speaker-questions',params={'speaker_id':selected})
  assert scoped.json()['items']==[]
 assert (await ctx.client.post('/api/live/questions/'+code,json={**payload(a),'recipient_type':'participants'})).status_code==422
 assert (await ctx.client.post('/api/live/questions/'+code,json={**payload(),'recipient_type':'unknown'})).status_code==422

@pytest.mark.asyncio
async def test_speaker_link_can_start_without_assigned_activities(ctx,monkeypatch):
 await prepare(ctx,monkeypatch)
 response=await ctx.client.post(f"/api/events/{ctx.ids['event_a']}/live/share-link",json={'role':'speaker','hours':12})
 assert response.status_code==200,response.text
 claims=jwt.decode(response.json()['token'],'test-live-key-for-workspace-32bytes-minimum',algorithms=['HS256'],audience='engagement',issuer='guesthub')
 assert claims['identity_kind']=='speaker' and claims['role']=='speaker'
 assert claims['allowed_activity_ids']==[] and claims['allowed_speaker_ids']==[]
 assert claims['capabilities']==['prepare']
 assert (await ctx.client.get('/api/events/live/share/'+response.json()['code'])).status_code==200

@pytest.mark.asyncio
async def test_public_join_code_question_inbox_works_without_live_activity(ctx,monkeypatch):
 a,b=await prepare(ctx,monkeypatch)
 async with _Session() as db:
  e=await db.get(Event,ctx.ids['event_a']);e.engagement_join_code='ABC123';await db.commit()
  before=await db.scalar(select(func.count()).select_from(Guest))
 base='/api/live/join/ABC123/questions'
 info=await ctx.client.get(base);assert info.status_code==200,info.text
 assert [s['id'] for s in info.json()['speakers']]==[a,b]
 welcome=await ctx.client.get(f"/api/events/{ctx.ids['event_a']}/live/welcome")
 assert welcome.json()['question_url']=='/l/ABC123/questions'
 data={**payload(a),'body':'How do I know I am ready for marriage?','submitted_name':'Ignored by default'}
 r=await ctx.client.post(base,json=data);assert r.status_code==201,r.text
 assert (await ctx.client.post('/api/live/join/abc123/questions',json=data)).json()['id']==r.json()['id']
 async with _Session() as db:
  row=await db.get(SpeakerQuestion,r.json()['id']);assert row.speaker_id==a and row.anonymous and row.submitted_name is None and row.guest_id is None
  assert before==await db.scalar(select(func.count()).select_from(Guest))
 assert (await ctx.client.post(base,json={**data,'body':'Changed'})).status_code==409
 named={**payload(b),'anonymous':False,'submitted_name':'Amina'}
 r=await ctx.client.post(base,json=named);assert r.status_code==201,r.text
 async with _Session() as db:
  row=await db.get(SpeakerQuestion,r.json()['id']);assert not row.anonymous and row.submitted_name=='Amina'
 assert (await ctx.client.post(base,json=payload('wrong-event-speaker'))).status_code==422
 assert (await ctx.client.get('/api/live/join/ZZZ999/questions')).status_code==404

@pytest.mark.asyncio
async def test_join_questions_apply_event_and_speaker_publication_gates(ctx,monkeypatch):
 await prepare(ctx,monkeypatch)
 async with _Session() as db:
  e=await db.get(Event,ctx.ids['event_a']);e.engagement_join_code='ABC123';e.speaker_enabled=False;await db.commit()
 assert (await ctx.client.get('/api/live/join/ABC123/questions')).status_code==404
 assert (await ctx.client.get(f"/api/events/{ctx.ids['event_a']}/live/welcome")).json()['question_url'] is None
 async with _Session() as db:
  e=await db.get(Event,ctx.ids['event_a']);e.speaker_enabled=True;e.status='ended';await db.commit()
 assert (await ctx.client.post('/api/live/join/ABC123/questions',json=payload())).status_code==201
 async with _Session() as db:
  e=await db.get(Event,ctx.ids['event_a']);e.cancelled=True;await db.commit()
 assert (await ctx.client.get('/api/live/join/ABC123/questions')).status_code==404


@pytest.mark.asyncio
async def test_join_questions_allow_a_shared_venue_without_losing_rate_protection(ctx,monkeypatch):
 await prepare(ctx,monkeypatch)
 async with _Session() as db:
  e=await db.get(Event,ctx.ids['event_a']);e.engagement_join_code='ABC123';await db.commit()
 from app import ratelimit
 calls=[]
 async def record(key,limit,window,**kwargs):
  calls.append((key,limit,window,kwargs));return len(calls)<4
 monkeypatch.setattr(ratelimit,'_hit',record)
 base='/api/live/join/ABC123/questions'
 for ip in ['192.0.2.1','192.0.2.1','192.0.2.2']:
  r=await ctx.client.post(base,json=payload(),headers={'cf-connecting-ip':ip});assert r.status_code==201,r.text
 assert calls[0][0]==calls[1][0] and calls[1][0]!=calls[2][0]
 assert all(c[1]==600 and c[2]==3600 and c[3]['fail_closed'] for c in calls)
 assert (await ctx.client.post(base,json=payload(),headers={'cf-connecting-ip':'192.0.2.1'})).status_code==429
