"""Real PostgreSQL acceptance for drafts, privacy, schedules and role scope.
Run only against an explicitly provided disposable WORKSPACE_TEST_DATABASE_URL.
"""
import os
import uuid
from datetime import datetime, timedelta, timezone
import pytest

URL=os.getenv('WORKSPACE_TEST_DATABASE_URL')
if not URL:
    pytest.skip('Set WORKSPACE_TEST_DATABASE_URL to an isolated PostgreSQL database',allow_module_level=True)
os.environ['DATABASE_URL']=URL
os.environ.setdefault('INTERNAL_SERVICE_TOKEN','workspace-test')
os.environ['REDIS_URL']='redis://127.0.0.1:1'
import httpx
from sqlalchemy import select
from app.auth import Identity,current_identity
from app.database import get_db
from sqlalchemy.ext.asyncio import create_async_engine,async_sessionmaker
from sqlalchemy.pool import NullPool
engine=create_async_engine(URL,poolclass=NullPool)
SessionLocal=async_sessionmaker(engine,expire_on_commit=False)
from app.main import app
from app.models import ActivityParticipant,EngagementActivity,ModerationItem,LiveDisplay
from app.routers import workspace

@pytest.fixture
def anyio_backend():return 'asyncio'

@pytest.fixture
async def ctx(monkeypatch):
    event=str(uuid.uuid4())
    from app.config import settings
    monkeypatch.setattr(settings,'internal_service_token','workspace-test-key-at-least-32-characters')
    async def database():
        async with SessionLocal() as db:yield db
    app.dependency_overrides[get_db]=database
    holder={'identity':Identity(identity_kind='staff',subject='owner',event_id=event,org_id='workspace-test',role='admin')}
    app.dependency_overrides[current_identity]=lambda:holder['identity']
    async def noop(*a,**k):pass
    monkeypatch.setattr(workspace,'publish',noop)
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app),base_url='http://test') as client:
        yield client,holder,event
    app.dependency_overrides.clear()
    await engine.dispose()

async def create(client,**kw):
    r=await client.post('/api/engagement/v1/workspace/drafts',json={'title':'Opening',**kw});assert r.status_code==201,r.text;return r.json()
async def cmd(client,a,action):
    return await client.post(f"/api/engagement/v1/workspace/activities/{a['id']}/command",json={'action':action,'expected_revision':a['config']['simple_revision']})

@pytest.mark.anyio
async def test_empty_draft_atomic_and_readiness(ctx):
    c,h,_=ctx;a=await create(c,options=['',''])
    assert a['questions']==[] and a['config']['anonymous'] is True
    assert (await cmd(c,a,'open')).status_code==422
    saved=await c.put(f"/api/engagement/v1/workspace/activities/{a['id']}",json={'title':'Edited','kind':'multiple','phase':'before','prompt':'Choose','options':['A','B'],'expected_revision':1})
    assert saved.status_code==200,saved.text
    stale=await c.put(f"/api/engagement/v1/workspace/activities/{a['id']}",json={'title':'Lost edit','expected_revision':1})
    assert stale.status_code==409
    opened=await cmd(c,saved.json(),'open');assert opened.status_code==200,opened.text
    assert opened.json()['questions'][0]['question_type']=='multiple_choice'
    assert opened.json()['config']['display_scene']=='welcome'
    modified=await c.put(f"/api/engagement/v1/workspace/activities/{a['id']}",json={'title':'Changed meaning','expected_revision':3})
    assert modified.status_code==409

@pytest.mark.anyio
async def test_anonymous_answers_and_private_notes(ctx):
    c,h,event=ctx;a=await create(c,kind='single',prompt='Choose',options=['A','B'],presenter_notes='PRIVATE-NOTE')
    opened=(await cmd(c,a,'open')).json();q=opened['questions'][0]
    h['identity']=Identity(identity_kind='guest',subject='REAL-GUEST-ID',name='REAL-NAME',email='secret@example.test',event_id=event,org_id='workspace-test',role='guest')
    state=await c.get(f"/api/engagement/v1/activities/{a['id']}/participate");assert state.status_code==200,state.text
    assert 'PRIVATE-NOTE' not in state.text and 'display_token' not in state.json()['activity']['config']
    submitted=await c.post(f"/api/engagement/v1/activities/{a['id']}/respond",json={'question_id':q['id'],'selected_option_ids':[q['options'][0]['id']],'idempotency_key':str(uuid.uuid4())})
    assert submitted.status_code==200,submitted.text
    async with SessionLocal() as db:
        p=await db.scalar(select(ActivityParticipant).where(ActivityParticipant.activity_id==a['id']))
        assert p.guest_id is None and p.display_name is None and p.anon_id!='REAL-GUEST-ID'
    h['identity']=Identity(identity_kind='staff',subject='moderator',event_id=event,org_id='workspace-test',role='moderator',capabilities=('moderate',))
    answer=await c.get(f"/api/engagement/v1/workspace/activities/{a['id']}/answers")
    assert answer.status_code==200,answer.text
    assert not any(x in answer.text for x in ['REAL-NAME','REAL-GUEST-ID','secret@example.test'])
    export=await c.get(f"/api/engagement/v1/workspace/activities/{a['id']}/export.csv")
    assert 'A' in export.text and 'REAL' not in export.text

@pytest.mark.anyio
async def test_speaker_is_scoped_and_not_legacy_staff(ctx):
    c,h,event=ctx;a=await create(c);other=await create(c,title='Other speaker')
    h['identity']=Identity(identity_kind='speaker',subject='speaker',event_id=event,org_id='workspace-test',role='speaker',capabilities=('prepare',),allowed_activity_ids=(a['id'],))
    listing=await c.get('/api/engagement/v1/workspace');assert [x['id'] for x in listing.json()['activities']]==[a['id']]
    assert (await c.get(f"/api/engagement/v1/workspace/activities/{other['id']}")).status_code==404
    assert (await c.get('/api/engagement/v1/activities')).status_code==403
    assert (await cmd(c,a,'open')).status_code==403
    assert (await c.put(f"/api/engagement/v1/workspace/activities/{a['id']}",json={'title':'Speaker draft','prompt':'Hello?','kind':'text','expected_revision':1})).status_code==200

@pytest.mark.anyio
async def test_schedule_and_closed_window(ctx):
    c,h,event=ctx;now=datetime.now(timezone.utc)
    a=await create(c,kind='rating',prompt='Useful?',phase='after',availability='scheduled',opens_at=(now+timedelta(hours=1)).isoformat(),closes_at=(now+timedelta(hours=2)).isoformat(),timezone='America/Chicago')
    published=await cmd(c,a,'publish');assert published.status_code==200,published.text
    assert published.json()['status']=='scheduled'
    async with SessionLocal() as db:
        changed=await workspace.schedule_tick(db,now+timedelta(hours=1,minutes=1));assert (a['id'],'live') in changed
    h['identity']=Identity(identity_kind='guest',subject='guest',event_id=event,org_id='workspace-test',role='guest')
    # Even with a delayed worker, actual wall-clock availability is authoritative.
    assert (await c.get(f"/api/engagement/v1/activities/{a['id']}/participate")).status_code==409
    async with SessionLocal() as db:
        changed=await workspace.schedule_tick(db,now+timedelta(hours=3));assert (a['id'],'closed') in changed

@pytest.mark.anyio
async def test_event_isolation_and_moderator_limits(ctx):
    c,h,event=ctx;a=await create(c)
    h['identity']=Identity(identity_kind='staff',subject='other',event_id='other',org_id='other',role='admin')
    assert (await c.get(f"/api/engagement/v1/workspace/activities/{a['id']}")).status_code==404
    h['identity']=Identity(identity_kind='staff',subject='mod',event_id=event,org_id='workspace-test',role='moderator',capabilities=('moderate',))
    assert (await c.post('/api/engagement/v1/workspace/drafts',json={'title':'Not allowed'})).status_code==403
    assert (await cmd(c,a,'open')).status_code==403

@pytest.mark.anyio
async def test_qna_questions_are_anonymous_and_approved_before_feature(ctx,monkeypatch):
    c,h,event=ctx
    async def noop(*args,**kwargs):pass
    from app import realtime
    monkeypatch.setattr(realtime,'publish_display',noop)
    a=await create(c,kind='qna',prompt='Ask the speaker')
    opened=await cmd(c,a,'open');assert opened.status_code==200,opened.text
    h['identity']=Identity(identity_kind='guest',subject='Guest-Name-Identity',name='Private name',event_id=event,org_id='workspace-test',role='guest')
    submitted=await c.post(f"/api/engagement/v1/activities/{a['id']}/qna",json={'text':'How can we prepare?'});assert submitted.status_code==201,submitted.text
    qid=submitted.json()['id']
    async with SessionLocal() as db:
        participant=await db.scalar(select(ActivityParticipant).where(ActivityParticipant.activity_id==a['id']))
        assert participant.guest_id is None and participant.display_name is None
        display=LiveDisplay(org_id='workspace-test',event_id=event,name='Main',display_code=uuid.uuid4().hex[:12],access_token=uuid.uuid4().hex,scene='welcome',settings={})
        db.add(display);await db.commit();did=display.id
    h['identity']=Identity(identity_kind='staff',subject='mod',event_id=event,org_id='workspace-test',role='moderator',capabilities=('moderate',))
    url=f"/api/engagement/v1/workspace/activities/{a['id']}/review"
    body={'source':'qna','item_id':qid,'display_id':did,'action':'feature'}
    assert (await c.post(url,json=body)).status_code==409
    assert (await c.post(url,json={**body,'action':'approve'})).status_code==200
    assert (await c.post(url,json=body)).status_code==200
    async with SessionLocal() as db:
        d=await db.get(LiveDisplay,did);assert d.settings['message']=='How can we prepare?'
    assert (await c.post(url,json={**body,'action':'hide'})).status_code==200
    async with SessionLocal() as db:
        d=await db.get(LiveDisplay,did);assert d.scene=='welcome' and not d.settings['message']

@pytest.mark.anyio
async def test_core_approval_proof_scoped_to_event_and_moderator(ctx,monkeypatch):
    c,h,event=ctx
    import jwt
    from app import realtime
    from app.config import settings
    async def noop(*args,**kwargs):pass
    monkeypatch.setattr(realtime,'publish_display',noop)
    now=datetime.now(timezone.utc)
    async with SessionLocal() as db:
        d=LiveDisplay(org_id='workspace-test',event_id=event,name='Main',display_code=uuid.uuid4().hex[:12],access_token=uuid.uuid4().hex,scene='welcome',settings={});db.add(d);await db.commit();did=d.id
    h['identity']=Identity(identity_kind='staff',subject='mod',event_id=event,org_id='workspace-test',role='moderator',capabilities=('moderate',))
    claims={'iss':'guesthub','aud':'engagement-question','iat':now,'exp':now+timedelta(seconds=60),'event_id':event,'org_id':'workspace-test','question_id':'question-1','text':'A parent asks anonymously','speaker':'Speaker A','action':'show'}
    proof=jwt.encode(claims,settings.internal_service_token,algorithm='HS256')
    url='/api/engagement/v1/workspace/speaker-question-display'
    assert (await c.post(url,json={'token':proof,'display_id':did})).status_code==200
    wrong=jwt.encode({**claims,'event_id':'another-event'},settings.internal_service_token,algorithm='HS256')
    assert (await c.post(url,json={'token':wrong,'display_id':did})).status_code==404
    h['identity']=Identity(identity_kind='speaker',subject='sp',event_id=event,org_id='workspace-test',role='speaker',capabilities=('prepare',))
    assert (await c.post(url,json={'token':proof,'display_id':did})).status_code==403
