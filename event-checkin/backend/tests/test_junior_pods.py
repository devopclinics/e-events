from datetime import datetime,timedelta,timezone
import pytest
from sqlalchemy import select
from conftest import _Session
from test_junior_programme import setup
from test_junior_team import add,person,shifts,users,key
from app.models import Event,User
from app.junior_models import JuniorScheduleState,JuniorVolunteerShift as Shift,JuniorVolunteerProfile as Profile
from app.services.junior_pods import targets

@pytest.mark.asyncio
async def test_squad_coverage_and_relief_require_real_arrival_count_ownership(ctx):
    root=await setup(ctx)
    result,_=await add(ctx,root,[person('lead@example.com',name='Lead One',staff_type='teacher'),person('floater@example.com',name='Floater One',staff_type='teacher'),person('support@example.com',name='Support One')],notify_email=False)
    ids=result['event_user_ids'];lead=(await shifts(ctx,root,[ids[0]],reminders_enabled=False))[0][0]
    floater=(await shifts(ctx,root,[ids[1]],classroom=None,station='Floater relief',reminders_enabled=False))[0][0]
    support=(await shifts(ctx,root,[ids[2]],reminders_enabled=False))[0][0]
    accounts=await users(ids)
    for u,s in zip(accounts,[lead,floater,support]):
        ctx.login(u);r=await ctx.client.post(root+f"/team/shifts/{s['id']}/checkin",json={'version':1,'physically_present':True});assert r.status_code==200,r.text
    ctx.login(accounts[0]);mine=(await ctx.client.get(root+'/team/mine')).json();s=mine['shifts'][0]
    assert {p['role'] for p in s['squad']['members']}=={'lead','support'}
    assert 'allergy' not in str(s['squad']).lower()
    r=await ctx.client.post(root+'/team/relief',json={'request_id':key(),'outgoing_shift_id':lead['id'],'version':1});assert r.status_code==200,r.text;relief=r.json()
    assert (await ctx.client.post(root+f"/team/shifts/{lead['id']}/checkout",json={'version':1,'physically_present':True})).status_code==409
    ctx.login(ctx.ids['user_a']);view=(await ctx.client.get(root+'/team/dashboard')).json();assert len(view['available_floaters'])==1
    r=await ctx.client.post(root+f"/team/relief/{relief['id']}/dispatch",json={'version':1,'incoming_shift_id':floater['id']});assert r.status_code==200,r.text
    assert next(p for p in (await ctx.client.get(root+'/team/dashboard')).json()['pods'][0]['members'] if p['id']==lead['id'])['status']=='Checked in'
    # Supervisor dispatch alone never authorises break. Incoming floater must confirm in person.
    body={'version':2,'physically_present':True,'headcount':0,'snapshot_token':'stale'}
    assert (await ctx.client.post(root+f"/team/relief/{relief['id']}/arrive",json=body)).status_code==403
    ctx.login(accounts[1]);mine=(await ctx.client.get(root+'/team/mine')).json();rel=mine['shifts'][0]['squad']['reliefs'][0];body['snapshot_token']=rel['current_snapshot']['token']
    assert (await ctx.client.post(root+f"/team/relief/{relief['id']}/arrive",json={**body,'headcount':99})).status_code==409
    r=await ctx.client.post(root+f"/team/relief/{relief['id']}/arrive",json=body);assert r.status_code==200,r.text
    ctx.login(ctx.ids['user_a']);view=(await ctx.client.get(root+'/team/dashboard')).json();room=view['pods'][0];assert next(p for p in room['members'] if p['id']==lead['id'])['status']=='On break';assert room['on_duty']=={'lead':1,'support':1};assert view['summary']['on_duty']==2;assert not view['available_floaters']
    ctx.login(accounts[0]);r=await ctx.client.post(root+f"/team/relief/{relief['id']}/return",json={'version':3,'physically_present':True});assert r.status_code==200,r.text
    ctx.login(ctx.ids['user_a']);assert len((await ctx.client.get(root+'/team/dashboard')).json()['available_floaters'])==1

@pytest.mark.asyncio
async def test_lead_relief_requires_teacher_and_non_admin_cannot_dispatch(ctx):
    root=await setup(ctx);result,_=await add(ctx,root,[person('teacher@example.com',staff_type='teacher'),person('float@example.com')],notify_email=False);ids=result['event_user_ids'];accounts=await users(ids)
    lead=(await shifts(ctx,root,[ids[0]],reminders_enabled=False))[0][0];floater=(await shifts(ctx,root,[ids[1]],classroom=None,station='Floater relief',reminders_enabled=False))[0][0]
    for u,s in zip(accounts,[lead,floater]):
        ctx.login(u);assert (await ctx.client.post(root+f"/team/shifts/{s['id']}/checkin",json={'version':1,'physically_present':True})).status_code==200
    ctx.login(accounts[0]);r=(await ctx.client.post(root+'/team/relief',json={'request_id':key(),'outgoing_shift_id':lead['id'],'version':1})).json();body={'version':1,'incoming_shift_id':floater['id']}
    assert (await ctx.client.post(root+f"/team/relief/{r['id']}/dispatch",json=body)).status_code==403
    ctx.login(ctx.ids['user_a']);assert (await ctx.client.post(root+f"/team/relief/{r['id']}/dispatch",json=body)).status_code==409

def test_targets_only_from_approved_rows_and_explicit_roles():
    now=datetime(2026,12,25,9);row={'date':'2026-12-25','start':'08:00','end':'10:00','timezone':'UTC','classroom':'Group A','required_leads':'1','required_support':'2'}
    assert targets({'source_rows':[row],'draft_rows':[row]},'Group A',now) is None
    assert targets({'rows':[row]},'Group A',now)=={'lead':1,'support':2}
    assert targets({'rows':[{**row,'required_support':''}]},'Group A',now) is None
    assert targets({'rows':[row]},'Group B',now) is None

@pytest.mark.asyncio
async def test_duplicate_merge_needs_explicit_identity_confirmation_versions_and_preserves_global_account(ctx):
    root=await setup(ctx);result,_=await add(ctx,root,[person('aisha@example.com',name='Aisha Raji'),person('aishah@example.com',name='Aishah Raji',phone='+12025550147')],notify_email=False);a,b=result['event_user_ids'];accounts=await users([a,b]);pairs=(await ctx.client.get(root+'/team/duplicates')).json()['candidates'];assert pairs and pairs[0]['contacts_differ']
    body={'primary_id':a,'duplicate_id':b,'primary_version':1,'duplicate_version':1}
    assert (await ctx.client.post(root+'/team/duplicates/merge',json=body)).status_code==400
    assert (await ctx.client.post(root+'/team/duplicates/merge',json={**body,'confirmed_same_person':True,'duplicate_version':999})).status_code==409
    response=await ctx.client.post(root+'/team/duplicates/merge',json={**body,'confirmed_same_person':True});assert response.status_code==200,response.text
    assert b not in [p['event_user_id'] for p in (await ctx.client.get(root+'/team')).json()['people']]
    async with _Session() as db:
        assert await db.get(User,accounts[1].id)
        assert await db.get(Profile,b) is None
    ctx.login(accounts[1]);assert (await ctx.client.get(root+'/team/mine')).status_code==403

@pytest.mark.asyncio
async def test_squad_support_notes_require_support_permission_current_shift_and_assigned_room(ctx):
    from test_junior_programme import child,drop,act
    from app.junior_models import JuniorChild,JuniorConfig
    from app.services.junior_permissions import entry
    root=await setup(ctx);c=await child(ctx,root);c=await drop(ctx,root,c);c=await act(ctx,root,c,'classroom')
    result,_=await add(ctx,root,[person('t@example.com',staff_type='teacher')],notify_email=False);eid=result['event_user_ids'][0];account=(await users([eid]))[0];shift=(await shifts(ctx,root,[eid],reminders_enabled=False))[0][0]
    async with _Session() as db:
        record=await db.get(JuniorChild,c['id']);record.allergy_notes='Restricted allergy note';await db.commit()
    ctx.login(account);assert (await ctx.client.post(root+f"/team/shifts/{shift['id']}/checkin",json={'version':1,'physically_present':True})).status_code==200
    data=(await ctx.client.get(root+'/team/mine')).json();assert 'Restricted allergy note' not in str(data)
    async with _Session() as db:
        cfg=await db.get(JuniorConfig,ctx.ids['event_a']);cfg.staff={**cfg.staff,account.id:entry('volunteer',['checkin','support'])};await db.commit()
    data=(await ctx.client.get(root+'/team/mine')).json();assert data['shifts'][0]['squad']['support_notes'][0]['allergy_notes']=='Restricted allergy note'
    async with _Session() as db:
        profile=await db.get(Profile,eid);profile.classrooms=[];await db.commit()
    assert 'Restricted allergy note' not in str((await ctx.client.get(root+'/team/mine')).json())

def test_template_retains_numeric_zero_role_targets():
    from app.services.junior_schedule import parse_grid,HEADERS
    row=['slot','2026-12-25','08:00','10:00','UTC','Classroom coverage','Group A','',1,1,0]
    parsed=parse_grid([HEADERS,row],'UTC')[0]
    assert parsed['required_leads']=='1' and parsed['required_support']=='0'

@pytest.mark.asyncio
async def test_reviewed_pod_schedule_projects_consistently_to_mine_and_live_coverage_without_notices(ctx):
    from sqlalchemy import func
    from app.junior_models import JuniorVolunteerMessage,JuniorVolunteerNotice
    root=await setup(ctx);result,_=await add(ctx,root,[person('teacher@example.com',name='Teacher One',staff_type='teacher'),person('support@example.com',name='Support One')],notify_email=False);accounts=await users(result['event_user_ids'])
    now=datetime.now(timezone.utc);start=now-timedelta(minutes=5);end=now+timedelta(minutes=55)
    base={'date':start.strftime('%Y-%m-%d'),'start':start.strftime('%H:%M'),'end':end.strftime('%H:%M'),'timezone':'UTC','classroom':'Group A'}
    rows=[{**base,'row_id':'lead','task':'Classroom coverage','staff':'teacher@example.com','required_staff':'1','required_leads':'1','required_support':'0'},{**base,'row_id':'support','task':'Additional support','staff':'support@example.com','required_staff':'2','required_leads':'0','required_support':'2'}]
    preview=await ctx.client.post(root+'/team/schedule/preview',json={'rows':rows});assert preview.status_code==200,preview.text;assert preview.json()['issues']==0
    result=await ctx.client.post(root+'/team/schedule/apply',json={'rows':rows,'fingerprint':preview.json()['fingerprint']});assert result.status_code==200,result.text
    for account in accounts:
        ctx.login(account);mine=(await ctx.client.get(root+'/team/mine')).json();shift=mine['shifts'][0];assert {p['role'] for p in shift['squad']['members']}=={'lead','support'}
        assert (await ctx.client.post(root+f"/team/shifts/{shift['id']}/checkin",json={'version':1,'physically_present':True})).status_code==200
    ctx.login(ctx.ids['user_a']);room=(await ctx.client.get(root+'/team/dashboard')).json()['pods'][0]
    assert (await ctx.client.get(root+'/team/dashboard')).json()['summary']['coverage_gaps']==1
    assert room['required']=={'lead':1,'support':2} and room['on_duty']=={'lead':1,'support':1} and room['gaps']=={'lead':0,'support':1}
    async with _Session() as db:
        assert await db.scalar(select(func.count(JuniorVolunteerMessage.id)))==0
        assert await db.scalar(select(func.count(JuniorVolunteerNotice.id)))==0

@pytest.mark.asyncio
async def test_gala_childcare_task_uses_total_capacity_without_classroom_role_targets(ctx):
    root=await setup(ctx);await add(ctx,root,[person('gala@example.com')],notify_email=False)
    row={'row_id':'gala','date':'2026-12-25','start':'18:00','end':'20:00','timezone':'UTC','classroom':'','task':'Gala childcare','staff':'gala@example.com','required_staff':'2','required_leads':'0','required_support':'0'}
    response=await ctx.client.post(root+'/team/schedule/preview',json={'rows':[row]});assert response.status_code==200,response.text;assert response.json()['issues']==0 and response.json()['vacancies']==1

@pytest.mark.asyncio
async def test_assigned_classroom_teacher_relief_preserves_scope_and_dispatch(ctx):
    from test_junior_access_profiles import save
    root=await setup(ctx)
    result,_=await add(ctx,root,[person('scoped-lead@example.com',staff_type='teacher'),person('cover@example.com',staff_type='teacher')],notify_email=False)
    ids=result['event_user_ids'];accounts=await users(ids)
    lead=(await shifts(ctx,root,[ids[0]],reminders_enabled=False))[0][0]
    floater=(await shifts(ctx,root,[ids[1]],classroom=None,station='Floater relief',reminders_enabled=False))[0][0]
    assert (await save(ctx,root,ids[0],'classroom_staff',scope='assigned')).status_code==200
    for user,shift in zip(accounts,[lead,floater]):
        ctx.login(user);assert (await ctx.client.post(root+f"/team/shifts/{shift['id']}/checkin",json={'version':1,'physically_present':True})).status_code==200
    ctx.login(accounts[0])
    assert (await ctx.client.post(root+'/team/relief',json={'request_id':key(),'outgoing_shift_id':floater['id'],'version':1})).status_code==404
    r=await ctx.client.post(root+'/team/relief',json={'request_id':key(),'outgoing_shift_id':lead['id'],'version':1});assert r.status_code==200,r.text
    url=root+'/team/relief/'+r.json()['id']
    assert (await ctx.client.post(url+'/dispatch',json={'version':1,'incoming_shift_id':floater['id']})).status_code==403
    ctx.login(ctx.ids['user_a']);assert (await ctx.client.post(url+'/dispatch',json={'version':1,'incoming_shift_id':floater['id']})).status_code==200
    ctx.login(accounts[1]);mine=(await ctx.client.get(root+'/team/mine')).json();rel=mine['shifts'][0]['squad']['reliefs'][0]
    assert (await ctx.client.post(url+'/arrive',json={'version':2,'physically_present':True,'headcount':0,'snapshot_token':rel['current_snapshot']['token']})).status_code==200
    ctx.login(accounts[0]);r=await ctx.client.post(url+'/return',json={'version':3,'physically_present':True});assert r.status_code==200,r.text
    assert (await ctx.client.post(root+'/team/relief/'+key()+'/return',json={'version':1,'physically_present':True})).status_code==404
