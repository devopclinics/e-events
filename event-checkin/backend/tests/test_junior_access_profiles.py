import uuid
import pytest
from sqlalchemy import select
from conftest import _Session
from app.models import EventUser,Membership
from app.junior_models import JuniorConfig,JuniorChild,JuniorVolunteerProfile
from app.services.junior_permissions import principal,can,profiles
from test_junior_programme import setup,child
from test_junior_permissions import invite

def test_new_reporting_permissions_are_independent_and_legacy_preserved():
    old=principal({'role':'volunteer','permissions':['reconcile']})
    new=principal({'role':'volunteer','permissions':['reconcile'],'schema':2})
    assert can(old,'reports') and can(old,'export_reports')
    assert not can(new,'reports') and not can(new,'export_reports')
    assert not can(principal({'role':'volunteer','permissions':['pickup'],'schema':2}),'dropoff')
    assert len(profiles())==6

async def save(ctx,root,eid,profile=None,permissions=None,scope='all',readonly=False):
    ctx.login(ctx.ids['user_a'])
    roster=(await ctx.client.get(root+'/team')).json()['people'];p=next(p for p in roster if p['event_user_id']==eid)
    return await ctx.client.post(root+'/team/access',json={'request_id':str(uuid.uuid4()),'event_user_ids':[eid],'expected_versions':{eid:p['version']},'role':'volunteer','profile':profile,'permissions':permissions or [],'scope':scope,'read_only':readonly,'notify_email':False,'permission_schema':2})

@pytest.mark.asyncio
async def test_scoped_child_lists_direct_links_and_badges(ctx):
    root=await setup(ctx);a=await child(ctx,root,name='Allowed child');b=await child(ctx,root,name='Other room')
    user,eid=await invite(ctx,root)
    async with _Session() as db:
        other=await db.get(JuniorChild,b['id']);other.classroom='Group B'
        p=await db.get(JuniorVolunteerProfile,eid);p.classrooms=['Group A'];await db.commit()
    r=await save(ctx,root,eid,'classroom_staff',scope='assigned');assert r.status_code==200,r.text
    ctx.login(user)
    r=await ctx.client.get(root+'/children');assert r.status_code==200,r.text
    assert [c['id'] for c in r.json()]==[a['id']]
    assert (await ctx.client.get(root+f"/children/{a['id']}")).status_code==200
    for suffix in ['', '/history','/outing-qualification']:
        r=await ctx.client.get(root+f"/children/{b['id']}"+suffix);assert r.status_code==404,r.text
    r=await ctx.client.post(root+'/resolve',json={'token':'festio-jp:'+b['id']});assert r.status_code==404,r.text
    r=await ctx.client.post(root+f"/children/{a['id']}/actions",json={'request_id':str(uuid.uuid4()),'version':a['version'],'action':'classroom','classroom':'Group B'});assert r.status_code==403,r.text
    for endpoint in ['/reports','/reports/export','/notifications','/families','/outings','/team']:
        r=await ctx.client.get(root+endpoint);assert r.status_code==403,(endpoint,r.text)
    r=await ctx.client.get(root+'/config');assert r.json()['classroom_scope']=='assigned' and r.json()['classrooms']==['Group A']
    assert (await ctx.client.get(root+'/team/mine')).status_code==200

@pytest.mark.asyncio
async def test_viewer_cannot_mutate_or_export_but_can_read_reports(ctx):
    root=await setup(ctx);a=await child(ctx,root);user,eid=await invite(ctx,root)
    r=await save(ctx,root,eid,'viewer');assert r.status_code==200,r.text
    ctx.login(user)
    r=await ctx.client.get(root+'/reports');assert r.status_code==200,r.text
    assert (await ctx.client.get(root+'/reports/export')).status_code==403
    assert (await ctx.client.get(root+'/config')).json()['read_only']
    r=await ctx.client.post(root+f"/children/{a['id']}/actions",json={'request_id':str(uuid.uuid4()),'version':a['version'],'action':'classroom'});assert r.status_code==403,r.text
    ctx.login(ctx.ids['user_a'])
    r=await save(ctx,root,eid,permissions=['reports','export_reports'],readonly=True);assert r.status_code==200,r.text
    ctx.login(user);r=await ctx.client.get(root+'/reports/export');assert r.status_code==200,r.text
    async with _Session() as db:
        eu=await db.get(EventUser,eid);assert eu.event_role=='staff' and eu.feature_permissions=={}
        assert (await db.scalar(select(Membership).where(Membership.user_id==user.id))).role=='staff'

@pytest.mark.asyncio
async def test_unassigned_and_event_wide_capabilities_fail_closed(ctx):
    root=await setup(ctx);user,eid=await invite(ctx,root)
    r=await save(ctx,root,eid,'classroom_staff',scope='assigned');assert r.status_code==409,r.text
    r=await save(ctx,root,eid,permissions=['reports'],scope='assigned');assert r.status_code==422,r.text
    ctx.login(user)
    roster_before=(await ctx.client.get(root+'/children')).json()
    assert isinstance(roster_before,list)
    async with _Session() as db:
        cfg=await db.get(JuniorConfig,ctx.ids['event_a']);assert cfg.staff[user.id].get('scope','all')=='all'

@pytest.mark.asyncio
async def test_dropoff_permission_cannot_pick_up_or_move_children(ctx):
    root=await setup(ctx);a=await child(ctx,root);user,eid=await invite(ctx,root)
    r=await save(ctx,root,eid,permissions=['roster','dropoff']);assert r.status_code==200,r.text
    ctx.login(user)
    for action in ['release','classroom','outing_depart']:
        r=await ctx.client.post(root+f"/children/{a['id']}/actions",json={'request_id':str(uuid.uuid4()),'version':a['version'],'action':action});assert r.status_code==403,(action,r.text)

@pytest.mark.asyncio
async def test_scoped_own_shift_history_does_not_expose_other_classrooms(ctx):
    from datetime import datetime,timedelta
    from app.junior_models import JuniorVolunteerShift
    root=await setup(ctx);user,eid=await invite(ctx,root)
    async with _Session() as db:
        p=await db.get(JuniorVolunteerProfile,eid);p.classrooms=['Group A']
        db.add(JuniorVolunteerShift(event_id=ctx.ids['event_a'],event_user_id=eid,request_key=str(uuid.uuid4()),station='Old room',starts_at=datetime.utcnow()-timedelta(days=2),ends_at=datetime.utcnow()-timedelta(days=1),enabled=False,plan={'classroom':'Group B'},updated_by=ctx.ids['user_a'].id));await db.commit()
    r=await save(ctx,root,eid,'classroom_staff',scope='assigned');assert r.status_code==200,r.text
    ctx.login(user);r=await ctx.client.get(root+'/team/mine');assert r.status_code==200,r.text
    assert r.json()['shifts']==[]

@pytest.mark.asyncio
async def test_older_client_reconciliation_access_keeps_legacy_reporting(ctx):
    root=await setup(ctx);user,eid=await invite(ctx,root)
    ctx.login(ctx.ids['user_a'])
    p=next(p for p in (await ctx.client.get(root+'/team')).json()['people'] if p['event_user_id']==eid)
    body={'request_id':str(uuid.uuid4()),'event_user_ids':[eid],'role':'volunteer','permissions':['reconcile'],'expected_versions':{eid:p['version']},'notify_email':False}
    r=await ctx.client.post(root+'/team/access',json=body);assert r.status_code==200,r.text
    ctx.login(user);assert (await ctx.client.get(root+'/reports')).status_code==200
    r=await save(ctx,root,eid,permissions=['reconcile']);assert r.status_code==200,r.text
    ctx.login(user);assert (await ctx.client.get(root+'/reports')).status_code==403

@pytest.mark.asyncio
async def test_old_client_cannot_clear_new_scope_or_readonly_protection(ctx):
    root=await setup(ctx);user,eid=await invite(ctx,root)
    r=await save(ctx,root,eid,'viewer');assert r.status_code==200,r.text
    ctx.login(ctx.ids['user_a'])
    p=next(p for p in (await ctx.client.get(root+'/team')).json()['people'] if p['event_user_id']==eid)
    r=await ctx.client.post(root+'/team/access',json={'request_id':str(uuid.uuid4()),'event_user_ids':[eid],'role':'volunteer','permissions':['checkin'],'expected_versions':{eid:p['version']},'notify_email':False});assert r.status_code==409,r.text
    ctx.login(user);assert (await ctx.client.get(root+'/config')).json()['read_only']
