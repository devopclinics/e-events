import pytest
from sqlalchemy import select
from conftest import _Session
from test_junior_programme import setup,child
from test_junior_team import add,person,users
from app.models import Event
from app.junior_models import JuniorConfig,JuniorAudit

@pytest.mark.asyncio
async def test_room_save_is_scoped_persists_and_preserves_other_settings(ctx):
    root=await setup(ctx);team,_=await add(ctx,root)
    before=(await ctx.client.get(root+'/config')).json()
    r=await ctx.client.put(root+'/classrooms',json={'expected_classrooms':['Group A','Group B'],'classrooms':['Group A','Group B',' New Room ','New Room','']});assert r.status_code==200,r.text;assert r.json()['classrooms']==['Group A','Group B','New Room']
    after=(await ctx.client.get(root+'/config')).json();assert after['classrooms']==r.json()['classrooms']
    for key in ['staff','enabled','notifications_enabled','dropoff_start_date']:assert before[key]==after[key]
    async with _Session() as db:
        assert not (await db.scalars(select(JuniorConfig).where(JuniorConfig.event_id!=ctx.ids['event_a']))).all()
        audit=await db.scalar(select(JuniorAudit).where(JuniorAudit.action=='classrooms_updated'));assert audit.detail['classrooms'][-1]=='New Room'

@pytest.mark.asyncio
async def test_stale_save_is_rejected_without_losing_new_rooms(ctx):
    root=await setup(ctx);body={'expected_classrooms':['Group A','Group B'],'classrooms':['Group A','Group B','New Room']}
    assert (await ctx.client.put(root+'/classrooms',json=body)).status_code==200
    body['classrooms']=['Group A','Group B','Lost update'];r=await ctx.client.put(root+'/classrooms',json=body);assert r.status_code==409,r.text
    assert (await ctx.client.get(root+'/config')).json()['classrooms'][-1]=='New Room'

@pytest.mark.asyncio
async def test_staff_and_other_events_cannot_change_classrooms(ctx):
    root=await setup(ctx);team,_=await add(ctx,root,[person(role='supervisor')]);ctx.login((await users(team['event_user_ids']))[0])
    body={'expected_classrooms':['Group A','Group B'],'classrooms':['Group A','Group B','New Room']}
    assert (await ctx.client.put(root+'/classrooms',json=body)).status_code==403
    ctx.login(ctx.ids['user_b']);assert (await ctx.client.put(root+'/classrooms',json=body)).status_code==404

@pytest.mark.asyncio
async def test_classrooms_used_by_children_or_volunteers_cannot_be_removed(ctx):
    root=await setup(ctx);await child(ctx,root)
    r=await ctx.client.put(root+'/classrooms',json={'expected_classrooms':['Group A','Group B'],'classrooms':['Group B']});assert r.status_code==409,r.text
    await add(ctx,root,[person(classrooms=['Group B'])])
    r=await ctx.client.put(root+'/classrooms',json={'expected_classrooms':['Group A','Group B'],'classrooms':['Group A']});assert r.status_code==409,r.text

@pytest.mark.asyncio
async def test_practice_rooms_can_save_without_enabling_any_sending(ctx):
    root=await setup(ctx)
    async with _Session() as db:
        e=await db.get(Event,ctx.ids['event_a']);e.is_test=True;e.setup_preferences={'junior_practice_source':'source'};await db.commit()
    r=await ctx.client.put(root+'/classrooms',json={'expected_classrooms':['Group A','Group B'],'classrooms':['Group A','Group B','Practice room']});assert r.status_code==200,r.text
    cfg=(await ctx.client.get(root+'/config')).json();assert cfg['practice_mode'] and not cfg['notifications_enabled']
    async with _Session() as db:assert not (await db.get(JuniorConfig,ctx.ids['event_a'])).volunteer_reminders_enabled

@pytest.mark.asyncio
async def test_saving_other_settings_without_rooms_preserves_latest_classrooms(ctx):
    root=await setup(ctx)
    r=await ctx.client.put(root+'/classrooms',json={'expected_classrooms':['Group A','Group B'],'classrooms':['Group A','Group B','Room C']});assert r.status_code==200,r.text
    r=await ctx.client.put(root+'/config',json={'enabled':True,'staff':{},'notifications_enabled':False});assert r.status_code==200,r.text
    assert r.json()['classrooms']==['Group A','Group B','Room C']

@pytest.mark.asyncio
async def test_saved_rooms_sync_explicit_group_links_and_remove_deleted_mapping(ctx):
    root=await setup(ctx)
    async with _Session() as db:
        e=await db.get(Event,ctx.ids['event_a']);e.setup_preferences={**(e.setup_preferences or {}),'junior_programme':{'revision':4,'workflow_id':None,'groups':[{'key':'A','label':'Group A','age_groups':['2'],'classrooms':['Group A']},{'key':'D','label':'Group D','age_groups':['7-8'],'classrooms':[]}]}};await db.commit()
    rooms=['Group A, Ages 2 (Congress II)','Group D - Class 1 (Chamber)','Group D - Class 2 (Caucus)']
    r=await ctx.client.put(root+'/classrooms',json={'expected_classrooms':['Group A','Group B'],'classrooms':rooms});assert r.status_code==200,r.text
    data=(await ctx.client.get(root+'/programme')).json();assert data['groups'][0]['classrooms']==rooms[:1];assert data['groups'][1]['classrooms']==rooms[1:];assert data['settings']['revision']==5
    r=await ctx.client.put(root+'/classrooms',json={'expected_classrooms':rooms,'classrooms':rooms[:2]});assert r.status_code==200,r.text
    data=(await ctx.client.get(root+'/programme')).json();assert data['groups'][1]['classrooms']==rooms[1:2];assert data['settings']['revision']==6


def test_group_room_sync_preserves_manual_mapping_and_does_not_guess_generic_room():
    from app.services.junior_programme import classroom_groups
    from types import SimpleNamespace
    e=SimpleNamespace(setup_preferences={'junior_programme':{'groups':[{'key':'A','label':'Group A','classrooms':[]},{'key':'B','label':'Group B','classrooms':['Group A (Shared room)']}]}})
    groups=classroom_groups(e,['Group A (Shared room)','Room A','Library'])
    assert groups[0]['classrooms']==[] and groups[1]['classrooms']==['Group A (Shared room)']
    assert e.setup_preferences['junior_programme']['groups'][0]['classrooms']==[]


@pytest.mark.asyncio
async def test_legacy_stale_rooms_filtered_without_rewriting_staff_history(ctx):
    from app.services.junior_programme import assigned_classrooms
    from app.junior_models import JuniorVolunteerProfile
    root=await setup(ctx);team,_=await add(ctx,root,[person(classrooms=['Group A','Group B'])]);actor=(await users(team['event_user_ids']))[0]
    async with _Session() as db:
        e=await db.get(Event,ctx.ids['event_a']);cfg=await db.get(JuniorConfig,e.id);cfg.classrooms=['Group B'];e.setup_preferences={**(e.setup_preferences or {}),'junior_programme':{'revision':2,'groups':[{'key':'A','label':'Group A','classrooms':['Group A'],'age_groups':[]},{'key':'B','label':'Group B','classrooms':['Group B'],'age_groups':[]}]}};await db.commit()
        assert await assigned_classrooms(e,actor,db)==['Group B']
        assert (await db.get(JuniorVolunteerProfile,team['event_user_ids'][0])).classrooms==['Group A','Group B']
    data=(await ctx.client.get(root+'/programme')).json();assert data['groups'][0]['classrooms']==[] and data['groups'][1]['classrooms']==['Group B']
    r=await ctx.client.put(root+'/classrooms',json={'expected_classrooms':['Group B'],'classrooms':['Group B','Library']});assert r.status_code==200,r.text

@pytest.mark.asyncio
async def test_same_age_group_keeps_physical_room_counts_departures_and_staff_separate(ctx):
    from datetime import datetime
    from app.junior_models import JuniorChild
    from app.services import junior_days as days
    from test_junior_team import shifts
    root=await setup(ctx);chamber='Group D - Class 1, Ages 7-8 (Chamber)';caucus='Group D - Class 2, Ages 7-8 (Caucus)'
    async with _Session() as db:
        e=await db.get(Event,ctx.ids['event_a']);e.setup_preferences={**(e.setup_preferences or {}),'junior_programme':{'revision':1,'groups':[{'key':'D','label':'Group D','age_groups':['7-8'],'classrooms':[]}]}};await db.commit()
    r=await ctx.client.put(root+'/classrooms',json={'expected_classrooms':['Group A','Group B'],'classrooms':[chamber,caucus]});assert r.status_code==200,r.text
    async with _Session() as db:
        e=await db.get(Event,ctx.ids['event_a'])
        for index,(room,location) in enumerate([(chamber,'classroom'),(chamber,'classroom'),(caucus,'classroom'),(caucus,'clinic')]):db.add(JuniorChild(event_id=e.id,name='Test child '+str(index),age_group='7-8',classroom=room,location=location,programme_date=days.day(e)))
        await db.commit()
    team,_=await add(ctx,root,[person('chamber@example.com',name='Chamber teacher',classrooms=[chamber]),person('caucus@example.com',name='Caucus teacher',classrooms=[caucus])],notify_email=False)
    accounts=await users(team['event_user_ids'])
    for eid,room in zip(team['event_user_ids'],[chamber,caucus]):
        saved,_=await shifts(ctx,root,[eid],classroom=room,reminders_enabled=False)
        assert (await ctx.client.post(root+f"/team/shifts/{saved[0]['id']}/checkin",json={'version':1,'physically_present':True})).status_code==200
    data=(await ctx.client.get(root+'/programme')).json()
    assert data['classrooms']==[chamber,caucus] and data['group_counts']['D']['classroom']==3
    assert data['classroom_counts'][chamber]['classroom']==2 and data['classroom_counts'][caucus]['classroom']==1
    assert data['classroom_counts'][caucus]['clinic']==1 and data['classroom_away'][chamber]==[] and len(data['classroom_away'][caucus])==1
    coverage={p['classroom']:p for p in data['classroom_coverage']}
    assert [p['name'] for p in coverage[chamber]['on_duty']]==['Chamber teacher']
    assert [p['name'] for p in coverage[caucus]['on_duty']]==['Caucus teacher']
    ctx.login(accounts[1]);mine=(await ctx.client.get(root+'/programme')).json()
    assert set(mine['classroom_counts'])=={caucus} and [p['classroom'] for p in mine['classroom_coverage']]==[caucus]
