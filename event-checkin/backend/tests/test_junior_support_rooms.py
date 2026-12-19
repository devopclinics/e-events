import uuid
import pytest
from sqlalchemy import select
from conftest import _Session
from app.models import Event
from app.junior_models import JuniorConfig,JuniorVolunteerProfile as Profile,JuniorAudit
from test_junior_programme import setup,child
from test_junior_team import add,person,users,shifts

ROOM='Sensory Room/ Storage Room'
async def room(ctx):
    root=await setup(ctx)
    r=await ctx.client.put(root+'/support-rooms',json={'support_rooms':[ROOM],'expected_support_rooms':[]})
    assert r.status_code==200,r.text
    return root

@pytest.mark.asyncio
async def test_support_room_is_saved_separately_and_other_settings_preserved(ctx):
    root=await room(ctx)
    cfg=(await ctx.client.get(root+'/config')).json()
    assert cfg['support_rooms']==[ROOM] and cfg['classrooms']==['Group A','Group B']
    assert cfg['staff_rooms']==['Group A','Group B',ROOM]
    r=await ctx.client.put(root+'/config',json={'enabled':True,'notifications_enabled':False})
    assert r.status_code==200 and r.json()['support_rooms']==[ROOM]
    async with _Session() as db:
        assert (await db.get(JuniorConfig,ctx.ids['event_a'])).classrooms==['Group A','Group B']
        assert await db.scalar(select(JuniorAudit).where(JuniorAudit.action=='support_rooms_updated'))

@pytest.mark.asyncio
async def test_volunteers_can_be_assigned_and_scheduled_without_classroom_counts(ctx):
    root=await room(ctx)
    people,_=await add(ctx,root,[person(classrooms=[ROOM])],notify_email=False)
    ids=people['event_user_ids']
    team=(await ctx.client.get(root+'/team')).json()
    assert ROOM in team['classrooms'] and ROOM not in team['teaching_classrooms']
    assert next(p for p in team['people'] if p['event_user_id']==ids[0])['classrooms']==[ROOM]
    created,_=await shifts(ctx,root,ids,classroom=ROOM,station='Storage support',notify_email=False)
    assert created
    dashboard=(await ctx.client.get(root+'/team/dashboard')).json()
    assert next(s for s in dashboard['shifts'] if s['classroom']==ROOM)['snapshot']['room_type']=='support'
    assert all(c['classroom']!=ROOM for c in dashboard['classes'])
    assert dashboard['support_room_coverage']==[{'room':ROOM,'volunteers_on_duty':0}]
    # A staff shift keeps the room in use and blocks accidental removal.
    r=await ctx.client.put(root+'/support-rooms',json={'support_rooms':[],'expected_support_rooms':[ROOM]})
    assert r.status_code==409

@pytest.mark.asyncio
async def test_children_cannot_be_assigned_to_support_room(ctx):
    root=await room(ctx);c=await child(ctx,root)
    r=await ctx.client.patch(root+'/children/'+c['id'],json={'version':c['version'],'name':c['name'],'classroom':ROOM,'reason':'Try non-classroom room'})
    assert r.status_code==400,r.text
    cfg=(await ctx.client.get(root+'/config')).json()
    assert ROOM not in cfg['classrooms']

@pytest.mark.asyncio
async def test_room_edits_are_scoped_admin_only_and_detect_stale_saves(ctx):
    root=await room(ctx)
    body={'support_rooms':[ROOM,'Other storage'],'expected_support_rooms':[]}
    assert (await ctx.client.put(root+'/support-rooms',json=body)).status_code==409
    team,_=await add(ctx,root,notify_email=False);ctx.login((await users(team['event_user_ids']))[0])
    body={'support_rooms':[],'expected_support_rooms':[ROOM]}
    assert (await ctx.client.put(root+'/support-rooms',json=body)).status_code==403
    ctx.login(ctx.ids['user_b'])
    assert (await ctx.client.put(root+'/support-rooms',json=body)).status_code==404

@pytest.mark.asyncio
async def test_classroom_and_support_room_names_cannot_overlap(ctx):
    root=await room(ctx)
    assert (await ctx.client.put(root+'/classrooms',json={'expected_classrooms':['Group A','Group B'],'classrooms':['Group A','Group B',ROOM]})).status_code==409
    assert (await ctx.client.put(root+'/support-rooms',json={'expected_support_rooms':[ROOM],'support_rooms':[ROOM,'group a']})).status_code==409
    assert (await ctx.client.put(root+'/config',json={'enabled':True,'classrooms':[ROOM]})).status_code==409

@pytest.mark.asyncio
async def test_support_only_assignment_does_not_expose_classroom_children(ctx):
    root=await room(ctx);await child(ctx,root)
    people,_=await add(ctx,root,[person(classrooms=[ROOM],role='volunteer',permissions=['roster'])],notify_email=False)
    eid=people['event_user_ids'][0]
    async with _Session() as db:
        p=await db.get(Profile,eid);version=p.version
    r=await ctx.client.post(root+'/team/access',json={'request_id':str(uuid.uuid4()),'event_user_ids':[eid],'expected_versions':{eid:version},'role':'volunteer','permissions':['roster'],'scope':'assigned','read_only':False,'permission_schema':2,'notify_email':False})
    assert r.status_code==200,r.text
    ctx.login((await users([eid]))[0])
    children=await ctx.client.get(root+'/children')
    assert children.status_code==200 and children.json()==[],children.text

@pytest.mark.asyncio
async def test_schedule_preparation_assigns_staff_without_converting_support_room(ctx):
    from test_junior_schedule import row
    root=await room(ctx);people,_=await add(ctx,root,notify_email=False)
    r=await ctx.client.post(root+'/team/schedule/prepare-classrooms',json={'rows':[row('one@example.com',classroom=ROOM)]})
    assert r.status_code==200,r.text
    assert r.json()['classrooms_added']==0 and r.json()['staff_assignments_added']==1
    cfg=(await ctx.client.get(root+'/config')).json()
    assert cfg['classrooms']==['Group A','Group B'] and cfg['support_rooms']==[ROOM]
    async with _Session() as db:
        assert ROOM in (await db.get(Profile,people['event_user_ids'][0])).classrooms

@pytest.mark.asyncio
async def test_inventory_can_be_issued_to_support_room_without_creating_classroom(ctx):
    from test_junior_inventory import add as inventory_add,act as inventory_act
    root=await room(ctx)
    item,_=await inventory_add(ctx,root)
    response,_=await inventory_act(ctx,root,item,1,'issue',2,responsible='Storage volunteer',classroom=ROOM)
    assert response.status_code==200,response.text
    ledger=(await ctx.client.get(root+'/inventory/'+item+'/ledger')).json()
    assert ledger['outstanding'][0]['classroom']==ROOM
    cfg=(await ctx.client.get(root+'/config')).json()
    assert ROOM in cfg['support_rooms'] and ROOM not in cfg['classrooms']
