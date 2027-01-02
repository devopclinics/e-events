"""Run against the disposable WORKSPACE_TEST_DATABASE_URL only."""
import pytest
from dataclasses import replace
from sqlalchemy import select,func
from fastapi import HTTPException
from test_simple_workspace import ctx,create,SessionLocal
from app.models import EngagementActivity,LiveDisplay,ActivityParticipant,ParticipantResponse,ActivityQuestion
from app.routers import workspace,operations
from app import realtime

@pytest.fixture
async def advance_ctx(ctx,monkeypatch):
 async def noop(*a,**k):pass
 monkeypatch.setattr(realtime,'publish_display',noop)
 monkeypatch.setattr(operations,'_attach_connection_status',noop)
 return ctx

async def game(c,event,n=3):
 out=[]
 for i in range(n):
  a=await create(c,title=f'Round {i+1}',kind='single',prompt=f'Statement {i+1}',options=['Red flag','Green flag'])
  async with SessionLocal() as db:
   row=await db.get(EngagementActivity,a['id']);row.config={**row.config,'game_group':event,'game_round':i+1};await db.commit()
  out.append((await c.get('/api/engagement/v1/workspace/activities/'+a['id'])).json())
 return out
async def display(c):
 r=await c.post('/api/engagement/v1/workspace/displays',json={'name':'Projector','scene':'welcome','settings':{'theme':'youth'}});assert r.status_code==201,r.text;return r.json()
async def advance(c,a,target,d,action='next'):
 return await c.post('/api/engagement/v1/workspace/activities/'+a['id']+'/advance',json={'action':action,'display_id':d['id'],'target_activity_id':target['id'],'expected_revision':a['config']['simple_revision'],'expected_target_revision':target['config']['simple_revision']})

@pytest.mark.anyio
async def test_start_next_preserves_votes_and_other_projectors(advance_ctx):
 c,h,e=advance_ctx;rounds=await game(c,e);d=await display(c);other=await display(c)
 started=await advance(c,rounds[0],rounds[0],d,'start');assert started.status_code==200,started.text;a=started.json();assert a['status']=='live'
 async with SessionLocal() as db:
  person=ActivityParticipant(activity_id=a['id'],anon_id='qa');db.add(person);await db.flush();db.add(ParticipantResponse(activity_id=a['id'],question_id=a['questions'][0]['id'],participant_id=person.id,idempotency_key='vote'));await db.commit()
 result=await advance(c,a,rounds[1],d);assert result.status_code==200,result.text;b=result.json();assert b['status']=='live' and b['questions'][0]['live_state']=='open'
 async with SessionLocal() as db:
  old=await db.get(EngagementActivity,a['id']);assert old.status=='closed';assert await db.scalar(select(func.count()).select_from(ParticipantResponse).where(ParticipantResponse.activity_id==a['id']))==1
  main=await db.get(LiveDisplay,d['id']);assert main.assigned_activity_id==b['id'] and main.scene=='question';untouched=await db.get(LiveDisplay,other['id']);assert untouched.scene=='welcome' and untouched.assigned_activity_id is None
 assert (await advance(c,a,rounds[1],d)).status_code==409
 async with SessionLocal() as db:assert (await db.get(EngagementActivity,rounds[2]['id'])).status=='draft'

@pytest.mark.anyio
async def test_invalid_target_does_not_close_current_or_change_screen(advance_ctx):
 c,h,e=advance_ctx;rows=await game(c,e);d=await display(c);a=(await advance(c,rows[0],rows[0],d,'start')).json()
 async with SessionLocal() as db:
  target=await db.get(EngagementActivity,rows[1]['id']);target.config={**target.config,'simple_draft':{**target.config['simple_draft'],'prompt':''}};await db.commit()
 response=await advance(c,a,rows[1],d);assert response.status_code==422
 async with SessionLocal() as db:
  assert (await db.get(EngagementActivity,a['id'])).status=='live';assert (await db.get(LiveDisplay,d['id'])).assigned_activity_id==a['id'];assert await db.scalar(select(func.count()).select_from(ActivityQuestion).where(ActivityQuestion.activity_id==rows[1]['id']))==0

@pytest.mark.anyio
async def test_scope_sequence_and_permissions(advance_ctx):
 c,h,e=advance_ctx;rows=await game(c,e);d=await display(c);a=(await advance(c,rows[0],rows[0],d,'start')).json()
 assert (await advance(c,a,rows[2],d)).status_code==409
 foreign=await create(c,title='Unrelated',kind='single',prompt='Other',options=['A','B']);assert (await advance(c,a,foreign,d)).status_code==409
 h['identity']=replace(h['identity'],event_id='another-event');assert (await advance(c,a,rows[1],d)).status_code==404
 h['identity']=replace(h['identity'],event_id=e,role='staff',capabilities=());assert (await advance(c,a,rows[1],d)).status_code==403

@pytest.mark.anyio
async def test_discussion_next_only_changes_display(advance_ctx):
 c,h,e=advance_ctx;rows=[]
 for i in range(2):
  a=await create(c,title=f'Discussion {i+1}',kind='text',prompt=f'Scenario {i+1}')
  async with SessionLocal() as db:
   obj=await db.get(EngagementActivity,a['id']);obj.config={**obj.config,'discussion_only':True};await db.commit()
  rows.append(a)
 d=await display(c);result=await advance(c,rows[0],rows[1],d);assert result.status_code==200,result.text;assert result.json()['status']=='draft' and result.json()['questions']==[]
 async with SessionLocal() as db:
  screen=await db.get(LiveDisplay,d['id']);assert screen.scene=='announcement' and screen.assigned_activity_id is None and screen.settings['message']=='Scenario 2'

@pytest.mark.anyio
async def test_mid_transaction_failure_rolls_back_everything(advance_ctx,monkeypatch):
 c,h,e=advance_ctx;rows=await game(c,e);d=await display(c);a=(await advance(c,rows[0],rows[0],d,'start')).json();original=workspace.materialize
 async def fail(activity,db):
  await original(activity,db)
  raise HTTPException(422,'Injected preparation failure')
 monkeypatch.setattr(workspace,'materialize',fail)
 assert (await advance(c,a,rows[1],d)).status_code==422
 async with SessionLocal() as db:
  assert (await db.get(EngagementActivity,a['id'])).status=='live';assert (await db.get(EngagementActivity,rows[1]['id'])).status=='draft';assert await db.scalar(select(func.count()).select_from(ActivityQuestion).where(ActivityQuestion.activity_id==rows[1]['id']))==0;assert (await db.get(LiveDisplay,d['id'])).assigned_activity_id==a['id']
