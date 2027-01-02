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
    assert (await cmd(c,a,'open')).status_code==422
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
async def test_qna_questions_are_anonymous_and_can_be_featured_without_review(ctx,monkeypatch):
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
    participant_proof=jwt.encode({**claims,'speaker':None,'recipient_label':'Participants'},settings.internal_service_token,algorithm='HS256')
    assert (await c.post(url,json={'token':participant_proof,'display_id':did})).status_code==200
    async with SessionLocal() as db:
        display=await db.get(LiveDisplay,did);assert display.settings['subtitle']=='For Participants'
    wrong=jwt.encode({**claims,'event_id':'another-event'},settings.internal_service_token,algorithm='HS256')
    assert (await c.post(url,json={'token':wrong,'display_id':did})).status_code==404
    h['identity']=Identity(identity_kind='speaker',subject='sp',event_id=event,org_id='workspace-test',role='speaker',capabilities=('prepare',))
    assert (await c.post(url,json={'token':proof,'display_id':did})).status_code==403
    scoped=jwt.encode({**claims,'operator_subject':'sp'},settings.internal_service_token,algorithm='HS256')
    assert (await c.post(url,json={'token':scoped,'display_id':did})).status_code==200
    borrowed=jwt.encode({**claims,'operator_subject':'another-speaker'},settings.internal_service_token,algorithm='HS256')
    assert (await c.post(url,json={'token':borrowed,'display_id':did})).status_code==403

@pytest.mark.anyio
async def test_names_are_per_submission_explicit_and_never_inferred(ctx):
    c,h,event=ctx;a=await create(c,kind='single',prompt='Choose',options=['A','B'])
    opened=(await cmd(c,a,'open')).json();q=opened['questions'][0]
    for subject,anonymous,name in [('one',False,'  Amina  '),('two',True,'Do not store this')]:
        h['identity']=Identity(identity_kind='guest',subject=subject,name='Registration name must not be used',event_id=event,org_id='workspace-test',role='guest')
        r=await c.post(f"/api/engagement/v1/activities/{a['id']}/respond",json={'question_id':q['id'],'selected_option_ids':[q['options'][0]['id']],'idempotency_key':str(uuid.uuid4()),'anonymous':anonymous,'submitted_name':name})
        assert r.status_code==200,r.text
    h['identity']=Identity(identity_kind='staff',subject='owner',event_id=event,org_id='workspace-test',role='admin')
    data=(await c.get(f"/api/engagement/v1/workspace/activities/{a['id']}/answers")).json()
    assert {r['submitted_name'] for r in data['responses']}=={'Amina',None}
    assert 'Registration name must not be used' not in str(data) and 'Do not store this' not in str(data)
    export=await c.get(f"/api/engagement/v1/workspace/activities/{a['id']}/export.csv")
    assert 'Amina' in export.text and 'Anonymous' in export.text
    async with SessionLocal() as db:
        participants=list((await db.scalars(select(ActivityParticipant).where(ActivityParticipant.activity_id==a['id']))).all())
        assert all(p.guest_id is None and p.display_name is None for p in participants)

@pytest.mark.anyio
async def test_named_qna_requires_explicit_choice_and_named_text_can_be_featured(ctx,monkeypatch):
    c,h,event=ctx
    from app import realtime
    async def noop(*args,**kwargs):pass
    monkeypatch.setattr(realtime,'publish_display',noop)
    a=await create(c,kind='qna',prompt='Ask the speaker');await cmd(c,a,'open')
    h['identity']=Identity(identity_kind='guest',subject='guest',event_id=event,org_id='workspace-test',role='guest')
    url=f"/api/engagement/v1/activities/{a['id']}/qna"
    assert (await c.post(url,json={'text':'Hello','anonymous':False,'submitted_name':' '})).status_code==422
    r=await c.post(url,json={'text':'My question','anonymous':False,'submitted_name':'Amina'});assert r.status_code==201,r.text;qid=r.json()['id']
    async with SessionLocal() as db:
        d=LiveDisplay(org_id='workspace-test',event_id=event,name='Main',display_code=uuid.uuid4().hex[:12],access_token=uuid.uuid4().hex,scene='welcome',settings={});db.add(d);await db.commit();did=d.id
    h['identity']=Identity(identity_kind='staff',subject='mod',event_id=event,org_id='workspace-test',role='moderator',capabilities=('moderate',))
    review=f"/api/engagement/v1/workspace/activities/{a['id']}/review";body={'source':'qna','item_id':qid,'display_id':did}
    assert (await c.post(review,json={**body,'action':'feature'})).status_code==200
    async with SessionLocal() as db:assert (await db.get(LiveDisplay,did)).settings['kicker']=='Response from Amina'

@pytest.mark.anyio
async def test_survey_name_choice_is_finalized_without_reidentifying_previous_submission(ctx):
    c,h,event=ctx;a=await create(c,kind='text',prompt='Your reflection')
    opened=(await cmd(c,a,'open')).json();q=opened['questions'][0]
    root=f"/api/engagement/v1/activities/{a['id']}"
    for subject,attribution in [('anonymous-guest',{}),('named-guest',{'anonymous':False,'submitted_name':'Amina'})]:
        h['identity']=Identity(identity_kind='guest',subject=subject,event_id=event,org_id='workspace-test',role='guest')
        r=await c.post(root+'/respond',json={'question_id':q['id'],'answer_value':'My reflection','idempotency_key':str(uuid.uuid4())});assert r.status_code==200,r.text
        r=await c.post(root+'/complete',json=attribution);assert r.status_code==200 and r.json()['completed'],r.text
        # Neither a late autosave nor a repeated complete can reidentify an
        # already-finalized anonymous response.
        r=await c.post(root+'/respond',json={'question_id':q['id'],'answer_value':'Changed','idempotency_key':str(uuid.uuid4()),'anonymous':False,'submitted_name':'New name'})
        assert r.status_code==409,r.text
        r=await c.post(root+'/complete',json={'anonymous':False,'submitted_name':'New name'});assert r.status_code==200
    h['identity']=Identity(identity_kind='staff',subject='owner',event_id=event,org_id='workspace-test',role='admin')
    result=(await c.get(f"/api/engagement/v1/workspace/activities/{a['id']}/answers")).json()
    assert {r['submitted_name'] for r in result['responses']}=={None,'Amina'}

@pytest.mark.anyio
async def test_all_simple_questions_are_visible_without_review_and_speaker_can_mark_answered(ctx):
    c,h,event=ctx;a=await create(c,kind='qna',prompt='Ask us');await cmd(c,a,'open')
    h['identity']=Identity(identity_kind='guest',subject='first',event_id=event,org_id='workspace-test',role='guest')
    root=f"/api/engagement/v1/activities/{a['id']}/qna"
    submitted=await c.post(root,json={'text':'A question ready for answers'});assert submitted.status_code==201,submitted.text
    qid=submitted.json()['id'];assert submitted.json()['status']=='open'
    h['identity']=Identity(identity_kind='guest',subject='second',event_id=event,org_id='workspace-test',role='guest')
    visible=await c.get(root);assert qid in [q['id'] for q in visible.json()]
    h['identity']=Identity(identity_kind='speaker',subject='speaker',event_id=event,org_id='workspace-test',role='speaker',capabilities=('prepare',),allowed_activity_ids=(a['id'],))
    action=f"/api/engagement/v1/workspace/activities/{a['id']}/review"
    assert (await c.post(action,json={'source':'qna','item_id':qid,'action':'answered'})).status_code==200
    assert (await c.post(action,json={'source':'qna','item_id':qid,'action':'feature','display_id':'none'})).status_code==404

@pytest.mark.anyio
async def test_speaker_creates_and_edits_own_activities_without_assignment(ctx):
    c,h,event=ctx
    unrelated=await create(c,title='Organizer private draft')
    h['identity']=Identity(identity_kind='speaker',subject='share:speaker:one',event_id=event,org_id='workspace-test',role='speaker',capabilities=('prepare',))
    assert (await c.get('/api/engagement/v1/workspace')).json()['activities']==[]
    a=await create(c,title='Speaker question',kind='text',prompt='What would you like to explore?',created_by='owner',config={'simple_workspace':False})
    assert a['status']=='draft' and not a['questions']
    async with SessionLocal() as db:
        stored=await db.get(EngagementActivity,a['id']);assert stored.created_by=='share:speaker:one' and stored.config['simple_workspace'] is True
    listing=(await c.get('/api/engagement/v1/workspace')).json()
    assert [x['id'] for x in listing['activities']]==[a['id']]
    assert listing['permissions']['prepare'] and listing['permissions']['control'] and not listing['permissions']['share']
    edited=await c.put(f"/api/engagement/v1/workspace/activities/{a['id']}",json={'title':'Edited speaker question','kind':'single','prompt':'Choose one','options':['First','Second'],'expected_revision':1})
    assert edited.status_code==200,edited.text
    assert edited.json()['config']['simple_draft']['prompt']=='Choose one'
    assert (await c.get(f"/api/engagement/v1/workspace/activities/{a['id']}/answers")).status_code==200
    assert (await c.get(f"/api/engagement/v1/workspace/activities/{a['id']}/export.csv")).status_code==200
    assert (await c.get(f"/api/engagement/v1/workspace/activities/{unrelated['id']}")).status_code==404
    h['identity']=Identity(identity_kind='speaker',subject='share:speaker:two',event_id=event,org_id='workspace-test',role='speaker',capabilities=('prepare',))
    assert (await c.get('/api/engagement/v1/workspace')).json()['activities']==[]
    assert (await c.get(f"/api/engagement/v1/workspace/activities/{a['id']}")).status_code==404
    assert (await c.put(f"/api/engagement/v1/workspace/activities/{a['id']}",json={'title':'Not mine','expected_revision':2})).status_code==404
    h['identity']=Identity(identity_kind='speaker',subject='share:speaker:one',event_id='another-event',org_id='workspace-test',role='speaker',capabilities=('prepare',))
    assert (await c.get(f"/api/engagement/v1/workspace/activities/{a['id']}")).status_code==404
    h['identity']=Identity(identity_kind='staff',subject='owner',event_id=event,org_id='workspace-test',role='admin')
    assert {x['id'] for x in (await c.get('/api/engagement/v1/workspace')).json()['activities']}=={a['id'],unrelated['id']}

@pytest.mark.anyio
async def test_speaker_runs_own_activity_and_projector_with_scope_checks(ctx,monkeypatch):
    c,h,event=ctx
    from app import realtime
    async def noop(*args,**kwargs):pass
    monkeypatch.setattr(realtime,'publish_display',noop)
    other=await create(c,title='Another speaker activity',prompt='Private question',options=['A','B'])
    other=(await cmd(c,other,'open')).json()
    h['identity']=Identity(identity_kind='speaker',subject='solo-speaker',event_id=event,org_id='workspace-test',role='speaker',capabilities=('prepare',))
    a=await create(c,title='My solo activity',prompt='Your choice?',options=['One','Two'])
    opened=await cmd(c,a,'open');assert opened.status_code==200,opened.text
    a=opened.json();qid=a['questions'][0]['id']
    made=await c.post('/api/engagement/v1/workspace/displays',json={'name':'Solo screen','scene':'welcome','settings':{'theme':'festio'}});assert made.status_code==201,made.text
    did=made.json()['id'];assert 'access_token' not in made.json()
    url='/api/engagement/v1/workspace/displays/'+did
    patch={'scene':'question','assigned_activity_id':a['id'],'settings':{'control_mode':'manual','follow_activity':False,'auto_follow_program':False,'results_question_id':qid,'results_question_ids':[qid]}}
    assert (await c.patch(url,json=patch)).status_code==200
    assert (await c.patch(url,json={**patch,'assigned_activity_id':other['id']})).status_code==404
    assert (await c.patch(url,json={**patch,'settings':{'results_question_ids':[other['questions'][0]['id']]}})).status_code==404
    assert (await c.patch(url,json={**patch,'settings':{'results_snapshot':{'private':'data'}}})).status_code==422
    assert (await c.patch(url,json={**patch,'assigned_workflow_run_id':'unrelated'})).status_code==422
    assert (await c.patch('/api/engagement/v1/control/displays/'+did,json=patch)).status_code==403
    assert (await cmd(c,other,'close')).status_code==404
    closed=await cmd(c,a,'close');assert closed.status_code==200
    assert (await c.patch(url,json={**patch,'scene':'results'})).status_code==200
    assert (await c.patch(url,json={'scene':'welcome','assigned_activity_id':None,'settings':{'results_question_ids':[qid]}})).status_code==200
    async with SessionLocal() as db:
        d=await db.get(LiveDisplay,did);assert d.scene=='welcome' and d.assigned_activity_id is None and d.assigned_workflow_run_id is None
        assert not d.settings['follow_activity'] and not d.settings['auto_follow_program'] and d.settings['results_question_ids']==[]
        foreign=LiveDisplay(org_id='workspace-test',event_id='another-event',name='Foreign',display_code=uuid.uuid4().hex,access_token=uuid.uuid4().hex,scene='welcome',settings={});db.add(foreign);await db.commit();foreign_id=foreign.id
    assert (await c.patch('/api/engagement/v1/workspace/displays/'+foreign_id,json=patch)).status_code==404
    assert (await c.get('/api/engagement/v1/workspace/displays')).json()[0]['id']==did

@pytest.mark.anyio
async def test_speaker_can_select_own_text_answers_without_global_moderation(ctx,monkeypatch):
    c,h,event=ctx
    from app import realtime
    async def noop(*args,**kwargs):pass
    monkeypatch.setattr(realtime,'publish_display',noop)
    speaker=Identity(identity_kind='speaker',subject='text-speaker',event_id=event,org_id='workspace-test',role='speaker',capabilities=('prepare',))
    h['identity']=speaker
    a=await create(c,kind='text',prompt='Your reflection?');a=(await cmd(c,a,'open')).json();qid=a['questions'][0]['id']
    display=(await c.post('/api/engagement/v1/workspace/displays',json={'name':'Text screen'})).json()
    h['identity']=Identity(identity_kind='guest',subject='anonymous-person',event_id=event,org_id='workspace-test',role='guest')
    assert (await c.post(f"/api/engagement/v1/activities/{a['id']}/respond",json={'question_id':qid,'answer_value':'A voluntary reflection','idempotency_key':str(uuid.uuid4())})).status_code==200
    h['identity']=speaker
    answers=(await c.get(f"/api/engagement/v1/workspace/activities/{a['id']}/answers")).json();mid=answers['moderation'][0]['id']
    action=f"/api/engagement/v1/workspace/activities/{a['id']}/review"
    assert (await c.post(action,json={'source':'text','item_id':mid,'action':'approve'})).status_code==200
    assert (await c.post(action,json={'source':'text','item_id':mid,'action':'feature','display_id':display['id']})).status_code==200
    async with SessionLocal() as db:
        d=await db.get(LiveDisplay,display['id']);assert d.settings['message']=='A voluntary reflection'
    assert (await c.get(f"/api/engagement/v1/activities/{a['id']}/moderation")).status_code==403

@pytest.mark.anyio
async def test_organizer_switches_screens_on_same_link_and_changes_only_target(ctx,monkeypatch):
    c,h,event=ctx
    from app import realtime
    async def noop(*a,**k):pass
    monkeypatch.setattr(realtime,'publish_display',noop)
    from app.routers import operations
    monkeypatch.setattr(operations,'publish_display',noop)
    first=await c.post('/api/engagement/v1/workspace/displays',json={'name':'Main','scene':'welcome','settings':{'theme':'youth'}})
    assert first.status_code==201,first.text
    first=first.json()
    second=(await c.post('/api/engagement/v1/workspace/displays',json={'name':'Other','scene':'welcome','settings':{'theme':'festio'}})).json()
    for scene in ['agenda','countdown','announcement','break','join','welcome']:
        changed=await c.patch('/api/engagement/v1/workspace/displays/'+first['id'],json={'scene':scene,'assigned_activity_id':None,'settings':{'control_mode':'manual','follow_activity':False}})
        assert changed.status_code==200,changed.text
        assert changed.json()['short_code']==first['short_code']
        assert changed.json()['scene']==scene
    rows=(await c.get('/api/engagement/v1/workspace/displays')).json()
    byid={d['id']:d for d in rows}
    assert byid[first['id']]['theme']=='youth' and byid[second['id']]['theme']=='festio'
    assert byid[second['id']]['scene']=='welcome'
    assert all('access_token' not in d and 'settings' not in d for d in rows)
    themed=await c.patch('/api/engagement/v1/workspace/displays/'+first['id'],json={'settings':{'theme':'ocean'}})
    assert themed.status_code==200 and themed.json()['short_code']==first['short_code']
    assert themed.json()['scene']=='welcome'

@pytest.mark.anyio
async def test_actual_frontend_scene_payload_is_accepted(ctx,monkeypatch):
    import json,subprocess,shutil
    from pathlib import Path
    binary=os.getenv('FRONTEND_NODE_BINARY') or shutil.which('node')
    if not binary:pytest.skip('Node is required for the frontend/backend contract test')
    helper=Path(__file__).resolve().parents[2]/'frontend/src/components/live/simpleWorkspace.mjs'
    code=f"import {{outputPatch}} from '{helper.as_uri()}';process.stdout.write(JSON.stringify(outputPatch({{id:'previous-poll',title:'Previous poll',questions:[{{id:'previous-question',status:'active'}}]}},'agenda','Readiness Lab')))"
    payload=json.loads(subprocess.check_output([binary,'--input-type=module','-e',code],text=True))
    c,h,event=ctx
    from app.routers import operations
    async def noop(*a,**k):pass
    monkeypatch.setattr(operations,'publish_display',noop)
    d=(await c.post('/api/engagement/v1/workspace/displays',json={'name':'Main','scene':'welcome','settings':{'theme':'youth'}})).json()
    response=await c.patch('/api/engagement/v1/workspace/displays/'+d['id'],json=payload)
    assert response.status_code==200,response.text
    result=response.json();assert result['scene']=='agenda' and result['short_code']==d['short_code']
    assert result['assigned_activity_id'] is None and result['settings']['title']==''

@pytest.mark.anyio
async def test_cached_workspace_can_clear_but_not_assign_a_session(ctx,monkeypatch):
    c,h,event=ctx
    from app.routers import operations
    async def noop(*a,**k):pass
    monkeypatch.setattr(operations,'publish_display',noop)
    d=(await c.post('/api/engagement/v1/workspace/displays',json={'name':'Cached workspace'})).json()
    url='/api/engagement/v1/workspace/displays/'+d['id']
    assert (await c.patch(url,json={'scene':'agenda','assigned_session_id':None})).status_code==200
    assert (await c.patch(url,json={'scene':'agenda','assigned_session_id':'a-session'})).status_code==422
    assert (await c.patch(url,json={'scene':'agenda','unexpected_field':None})).status_code==422

@pytest.mark.anyio
async def test_programme_navigation_scopes_sessions_and_preserves_link(ctx,monkeypatch):
    c,h,event=ctx
    from app.models import ProgramSession
    from app import realtime
    async def noop(*a,**k):pass
    monkeypatch.setattr(realtime,'publish_display',noop)
    main=(await c.post('/api/engagement/v1/workspace/displays',json={'name':'Programme projector','settings':{'theme':'youth'}})).json()
    async with SessionLocal() as db:
        db.add(ProgramSession(org_id='workspace-test',event_id=event,source_workflow_id='w',source_step_id='breakfast-step',source_key='breakfast',source_version=1,title='Breakfast',status='published',timezone='America/Chicago',sort_order=10));await db.commit()
    url='/api/engagement/v1/workspace/displays/'+main['id']+'/programme'
    r=await c.post(url,json={'source_step_id':'breakfast-step'});assert r.status_code==200,r.text
    assert r.json()['assigned_session_id']=='breakfast-step' and r.json()['short_code']==main['short_code'] and r.json()['scene']=='agenda'
    assert (await c.post(url,json={'source_step_id':'foreign-step'})).status_code==404
    r=await c.post(url,json={'source_step_id':None});assert r.status_code==200 and r.json()['assigned_session_id'] is None
    h['identity']=Identity(identity_kind='speaker',subject='speaker',event_id=event,org_id='workspace-test',role='speaker',capabilities=('prepare',))
    assert (await c.post(url,json={'source_step_id':'breakfast-step'})).status_code==403

@pytest.mark.anyio
async def test_programme_sync_refreshes_only_own_programme_displays(ctx,monkeypatch):
    c,h,event=ctx
    from app import realtime
    seen=[]
    async def pushed(display_id,*a,**k):seen.append(display_id)
    monkeypatch.setattr(realtime,'publish_display',pushed)
    d=(await c.post('/api/engagement/v1/workspace/displays',json={'name':'Agenda','scene':'agenda'})).json()
    body={'delivery_id':str(uuid.uuid4()),'event_type':'experience.program_session.upsert','occurred_at':'2027-01-01T10:00:00Z','org_id':'workspace-test','event_id':event,'source_id':'programme-source','source_version':1,'data':{'source_step_id':'programme-source','source_workflow_id':'w','source_key':'breakfast','title':'Breakfast','status':'published','starts_at':'2027-01-02T08:30:00-06:00','ends_at':'2027-01-02T09:00:00-06:00','timezone':'America/Chicago'}}
    response=await c.post('/api/engagement/internal/v1/program-events',headers={'X-Internal-Token':'workspace-test-key-at-least-32-characters'},json=body)
    assert response.status_code==200,response.text
    assert seen==[d['id']]
