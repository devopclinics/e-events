import uuid
import pytest
from sqlalchemy import select,func
from test_simple_workspace import ctx,cmd,SessionLocal
from app.auth import Identity
from app.models import ActivityParticipant,ParticipantResponse,EngagementActivity

async def survey(c,title,phase):
 cfg={'simple_workspace':True,'simple_kind':'survey','simple_phase':phase,'simple_revision':1,'simple_draft':{'prompt':'Complete five questions','options':[],'availability':'manual','timezone':'America/Chicago'},'anonymous':True,'leaderboard_enabled':False,'live_results_enabled':False,'moderation_enabled':True,'auto_start_enabled':False,'auto_close_enabled':False}
 r=await c.post('/api/engagement/v1/activities',json={'type':'survey','title':title,'config':cfg});assert r.status_code==201,r.text;a=r.json()
 for i in range(5):
  r=await c.post(f"/api/engagement/v1/activities/{a['id']}/questions",json={'question_type':'rating_5' if i<4 else 'short_text','prompt':f'Question {i+1}','sequence':i,'required':i<4});assert r.status_code==201,r.text
 return (await c.get('/api/engagement/v1/workspace/activities/'+a['id'])).json()

@pytest.mark.anyio
async def test_two_surveys_are_drafts_and_manual_open_preserves_all_questions(ctx):
 c,h,e=ctx;pre=await survey(c,'Pre-Event Survey','before');post=await survey(c,'Post-Event Survey','after')
 assert pre['status']==post['status']=='draft';assert len(pre['questions'])==len(post['questions'])==5
 r=await cmd(c,pre,'open');assert r.status_code==200,r.text;opened=r.json();assert len(opened['questions'])==5 and all(q['live_state']=='open' for q in opened['questions'])
 assert [q['id'] for q in pre['questions']]==[q['id'] for q in opened['questions']]
 async with SessionLocal() as db:assert (await db.get(EngagementActivity,post['id'])).status=='draft'
 h['identity']=Identity(identity_kind='guest',subject='real-guest',name='Private Identity',event_id=e,org_id='workspace-test',role='guest')
 state=await c.get(f"/api/engagement/v1/activities/{pre['id']}/participate");assert state.status_code==200,state.text;assert len(state.json()['activity']['questions'])==5
 root=f"/api/engagement/v1/activities/{pre['id']}"
 missing=await c.post(root+'/complete',json={});assert not missing.json()['completed'] and len(missing.json()['missing_question_ids'])==4
 invalid=await c.post(root+'/respond',json={'question_id':opened['questions'][0]['id'],'answer_value':6,'idempotency_key':str(uuid.uuid4())});assert invalid.status_code==422
 for q in opened['questions'][:4]:
  r=await c.post(root+'/respond',json={'question_id':q['id'],'answer_value':4,'idempotency_key':str(uuid.uuid4())});assert r.status_code==200,r.text
 completed=await c.post(root+'/complete',json={});assert completed.status_code==200 and completed.json()['completed'],completed.text
 again=await c.post(root+'/complete',json={});assert again.json()['completed_at']==completed.json()['completed_at']
 async with SessionLocal() as db:
  participant=await db.scalar(select(ActivityParticipant).where(ActivityParticipant.activity_id==pre['id']));assert participant.guest_id is None and participant.display_name is None and participant.completed_at
  assert await db.scalar(select(func.count()).select_from(ParticipantResponse).where(ParticipantResponse.activity_id==pre['id']))==4

@pytest.mark.anyio
async def test_short_answer_not_shared_with_other_participants(ctx):
 c,h,e=ctx;a=await survey(c,'Pre-Event Survey','before');opened=(await cmd(c,a,'open')).json();root=f"/api/engagement/v1/activities/{a['id']}"
 h['identity']=Identity(identity_kind='guest',subject='person-one',event_id=e,org_id='workspace-test',role='guest')
 r=await c.post(root+'/respond',json={'question_id':opened['questions'][4]['id'],'answer_value':'My private marriage concern','idempotency_key':str(uuid.uuid4())});assert r.status_code==200,r.text
 h['identity']=Identity(identity_kind='guest',subject='person-two',event_id=e,org_id='workspace-test',role='guest')
 state=await c.get(root+'/participate');assert state.status_code==200 and 'My private marriage concern' not in state.text
