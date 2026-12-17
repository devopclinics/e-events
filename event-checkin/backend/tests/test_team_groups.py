import pytest
from sqlalchemy import select,func
from conftest import _Session
from test_junior_programme import setup
from test_junior_team import add,person,users,shifts
from app.models import EventUser,EventTeamGroup as Group,EventTeamGroupMember as Member,Task,Guest,StaffAccessAudit,Membership
from app.junior_models import JuniorConfig,JuniorVolunteerProfile as Profile,JuniorVolunteerMessage as Message,JuniorVolunteerShift as Shift

async def fixture(ctx):
    root=await setup(ctx)
    result,_=await add(ctx,root,[person('one@example.com'),person('two@example.com')],notify_email=False)
    return root.replace('/junior','/team-groups'),root,result['event_user_ids']

def group(ids,**kw):return {'name':'Classroom team','domain':'junior','kind':'access','profile':'classroom_staff','scope':'assigned','member_ids':ids,**kw}
async def save(ctx,url,body):
    r=await ctx.client.post(url+'/preview',json=body);assert r.status_code==200,r.text
    preview=r.json();r=await ctx.client.post(url+'/save',json={**body,'preview_token':preview['preview_token']});assert r.status_code==200,r.text
    return r.json(),preview

@pytest.mark.asyncio
async def test_access_inherits_updates_removal_restores_no_messages(ctx):
    url,root,ids=await fixture(ctx)
    async with _Session() as db:guests=await db.scalar(select(func.count(Guest.id)))
    body=group(ids);g,preview=await save(ctx,url,body);assert len(preview['changes'])==2
    async with _Session() as db:
        cfg=await db.get(JuniorConfig,ctx.ids['event_a']);eu=await db.get(EventUser,ids[0]);assert cfg.staff[eu.user_id]['permissions']==['attention','movements','roster']
        assert await db.scalar(select(func.count(Message.id)))==0
        assert await db.scalar(select(func.count(Guest.id)))==guests
    body.update(id=g['id'],version=g['version'],permissions=['roster','dropoff']);g,_=await save(ctx,url,body)
    body.update(version=g['version'],member_ids=[ids[1]]);await save(ctx,url,body)
    async with _Session() as db:
        cfg=await db.get(JuniorConfig,ctx.ids['event_a']);a=await db.get(EventUser,ids[0]);b=await db.get(EventUser,ids[1]);assert cfg.staff[a.user_id]=='scanner';assert cfg.staff[b.user_id]['permissions']==['dropoff','roster']
    ctx.login((await users([ids[1]]))[0]);r=await ctx.client.get(root+'/config');assert r.status_code==200;assert r.json()['classroom_scope']=='assigned'
    assert (await ctx.client.get(url)).status_code==403

@pytest.mark.asyncio
async def test_preview_required_stale_members_and_conflicting_group(ctx):
    url,root,ids=await fixture(ctx);body=group(ids)
    assert (await ctx.client.post(url+'/save',json=body)).status_code==409
    preview=(await ctx.client.post(url+'/preview',json=body)).json()
    async with _Session() as db:
        p=await db.get(Profile,ids[1]);p.version+=1;await db.commit()
    assert (await ctx.client.post(url+'/save',json={**body,'preview_token':preview['preview_token']})).status_code==409
    async with _Session() as db:assert await db.scalar(select(func.count(Group.id)))==0
    g,_=await save(ctx,url,body)
    assert (await ctx.client.post(url+'/preview',json={**body,'id':g['id'],'version':0})).status_code==409
    assert (await ctx.client.post(url+'/preview',json={**body,'name':'Other group'})).status_code==200

@pytest.mark.asyncio
async def test_classroom_group_restore_and_manual_edit_guard(ctx):
    url,root,ids=await fixture(ctx);body=group(ids,kind='classroom',classrooms=['Group B']);g,_=await save(ctx,url,body)
    async with _Session() as db:assert (await db.get(Profile,ids[0])).classrooms==['Group B']
    r=await ctx.client.post(root+'/team/assign',json={'request_id':'group-test-assign','event_user_ids':ids,'classrooms':['Group A'],'notify_email':False});assert r.status_code==409,r.text
    body.update(id=g['id'],version=g['version'],archive=True);await save(ctx,url,body)
    async with _Session() as db:assert (await db.get(Profile,ids[0])).classrooms==['Group A']
    assert (await ctx.client.get(url)).json()['groups']==[]

@pytest.mark.asyncio
async def test_active_shift_and_invalid_rooms_are_blocked(ctx):
    url,root,ids=await fixture(ctx);await shifts(ctx,root,[ids[0]],notify_email=False)
    from datetime import datetime
    async with _Session() as db:
        shift=await db.scalar(select(Shift).where(Shift.event_user_id==ids[0]));shift.checked_in_at=datetime.utcnow();await db.commit()
    assert (await ctx.client.post(url+'/preview',json=group(ids))).status_code==409
    assert (await ctx.client.post(url+'/preview',json=group(ids,kind='classroom',classrooms=['Missing']))).status_code==422

@pytest.mark.asyncio
async def test_tasks_own_completion_new_members_and_history(ctx):
    url,root,ids=await fixture(ctx);body=group([ids[0]],kind='task',tasks=['Set up welcome desk','Count supplies']);g,_=await save(ctx,url,body)
    people=await users(ids);ctx.login(people[0]);mine=(await ctx.client.get(url+'/mine')).json();assert len(mine['tasks'])==2
    t=mine['tasks'][0];r=await ctx.client.post(url+'/tasks/'+t['id'],json={'status':'done','updated_at':t['updated_at']});assert r.status_code==200,r.text
    ctx.login(people[1]);assert (await ctx.client.post(url+'/tasks/'+t['id'],json={'status':'done','updated_at':t['updated_at']})).status_code==404
    ctx.login(ctx.ids['user_a']);body.update(id=g['id'],version=g['version'],member_ids=ids);g,_=await save(ctx,url,body)
    async with _Session() as db:assert await db.scalar(select(func.count(Task.id)))==4
    body.update(version=g['version'],member_ids=[ids[1]]);await save(ctx,url,body)
    async with _Session() as db:
        assert (await db.get(Task,t['id'])).status=='done';assert (await db.get(Task,t['id'])).assignee_user_id==people[0].id
        assert await db.scalar(select(func.count(Task.id)).where(Task.assignee_user_id.is_(None)))==1
        assert await db.scalar(select(func.count(Message.id)))==0

@pytest.mark.asyncio
async def test_tenant_and_inherited_admin_fail_closed(ctx):
    url,root,ids=await fixture(ctx);ctx.login(ctx.ids['user_b']);assert (await ctx.client.get(url)).status_code==404
    assert (await ctx.client.post(url+'/preview',json=group(ids))).status_code==404
    ctx.login(ctx.ids['user_a'])
    async with _Session() as db:
        eu=await db.get(EventUser,ids[0]);membership=await db.scalar(select(Membership).where(Membership.user_id==eu.user_id));membership.role='admin';await db.commit()
    assert (await ctx.client.post(url+'/preview',json=group(ids))).status_code==409

@pytest.mark.asyncio
async def test_event_access_existing_policy_audits_and_restore(ctx):
    url,root,ids=await fixture(ctx);body=group(ids,domain='event',profile='checkin_staff',scope='all');g,_=await save(ctx,url,body)
    async with _Session() as db:
        eu=await db.get(EventUser,ids[0]);assert eu.feature_permissions=={'scanner':'manage'};assert not eu.can_manage_guests
        assert await db.scalar(select(func.count(StaffAccessAudit.id)))==2
    ctx.login((await users(ids))[0]);assert (await ctx.client.post(url+'/preview',json=body)).status_code==403
    ctx.login(ctx.ids['user_a']);body.update(id=g['id'],version=g['version'],member_ids=[]);await save(ctx,url,body)
    async with _Session() as db:assert (await db.get(EventUser,ids[0])).feature_permissions=={}

@pytest.mark.asyncio
async def test_template_without_members_and_duplicate_name(ctx):
    url,root,ids=await fixture(ctx);await save(ctx,url,group([]))
    async with _Session() as db:assert await db.scalar(select(func.count(Member.id)))==0
    assert (await ctx.client.post(url+'/preview',json=group([]))).status_code==409
    assert len((await ctx.client.get(url)).json()['groups'])==1

@pytest.mark.asyncio
async def test_retry_save_does_not_duplicate_tasks_or_audit(ctx):
    url,root,ids=await fixture(ctx);body=group(ids,kind='task',tasks=['Prepare desk'])
    preview=(await ctx.client.post(url+'/preview',json=body)).json();payload={**body,'preview_token':preview['preview_token']}
    first=await ctx.client.post(url+'/save',json=payload);assert first.status_code==200
    second=await ctx.client.post(url+'/save',json=payload);assert second.status_code==200;assert second.json()['already_saved']
    async with _Session() as db:
        assert await db.scalar(select(func.count(Group.id)))==1
        assert await db.scalar(select(func.count(Task.id)))==2

@pytest.mark.asyncio
async def test_direct_access_edits_blocked_while_grouped(ctx):
    url,root,ids=await fixture(ctx);await save(ctx,url,group(ids))
    r=await ctx.client.post(root+'/team/access',json={'request_id':'guard-access-group','event_user_ids':ids,'role':'volunteer','permissions':['roster'],'expected_versions':{ids[0]:2,ids[1]:2},'permission_schema':2});assert r.status_code==409,r.text
    async with _Session() as db:uid=(await db.get(EventUser,ids[0])).user_id
    g,_=await save(ctx,url,group(ids,domain='event',name='Checkin group',profile='checkin_staff'))
    r=await ctx.client.patch(root.replace('/junior','')+'/members/'+uid+'/permissions',json={'access_profile':'team_member'});assert r.status_code==409,r.text

@pytest.mark.asyncio
async def test_read_only_member_cannot_complete_task_or_modify_group(ctx):
    url,root,ids=await fixture(ctx);await save(ctx,url,group([ids[0]],kind='task',tasks=['Read the guide']))
    await save(ctx,url,group([ids[0]],name='Readers',profile='viewer',scope='all',read_only=True))
    ctx.login((await users([ids[0]]))[0]);mine=(await ctx.client.get(url+'/mine')).json();t=mine['tasks'][0]
    r=await ctx.client.post(url+'/tasks/'+t['id'],json={'status':'done','updated_at':t['updated_at']});assert r.status_code==403,r.text
    assert (await ctx.client.post(url+'/preview',json=group([]))).status_code==403

@pytest.mark.asyncio
async def test_task_change_between_preview_and_save_requires_new_review(ctx):
    url,root,ids=await fixture(ctx);body=group(ids,kind='task',tasks=['Prepare desk']);g,_=await save(ctx,url,body)
    body.update(id=g['id'],version=g['version'],name='Prepare welcome')
    preview=(await ctx.client.post(url+'/preview',json=body)).json()
    ctx.login((await users(ids))[0]);t=(await ctx.client.get(url+'/mine')).json()['tasks'][0]
    assert (await ctx.client.post(url+'/tasks/'+t['id'],json={'status':'done','updated_at':t['updated_at']})).status_code==200
    ctx.login(ctx.ids['user_a']);r=await ctx.client.post(url+'/save',json={**body,'preview_token':preview['preview_token']});assert r.status_code==409,r.text

@pytest.mark.asyncio
async def test_retry_token_cannot_confirm_changed_payload(ctx):
    url,root,ids=await fixture(ctx);body=group(ids);g,preview=await save(ctx,url,body)
    r=await ctx.client.post(url+'/save',json={**body,'name':'Changed after review','preview_token':preview['preview_token']});assert r.status_code==409
    async with _Session() as db:assert (await db.get(Group,g['id'])).name=='Classroom team'

@pytest.mark.asyncio
async def test_classroom_template_protects_rooms_and_restore_baselines(ctx):
    url,root,ids=await fixture(ctx)
    await save(ctx,url,group([],kind='classroom',classrooms=['Group B']))
    r=await ctx.client.put(root+'/classrooms',json={'expected_classrooms':['Group A','Group B'],'classrooms':['Group A']});assert r.status_code==409,r.text
    r=await ctx.client.put(root+'/config',json={'enabled':True,'classrooms':['Group A']});assert r.status_code==409,r.text

@pytest.mark.asyncio
async def test_multiple_access_groups_union_removal_and_original_restore(ctx):
    url,root,ids=await fixture(ctx)
    viewer=group(ids,name='All volunteers',profile='viewer',scope='all',read_only=True)
    a,_=await save(ctx,url,viewer)
    teacher=group(ids,name='Teachers');b,review=await save(ctx,url,teacher)
    grant=review['changes'][0]['after']['grant']
    assert set(grant['permissions'])=={'roster','reports','movements','attention'}
    assert grant['scope']=='assigned' and not grant['read_only']
    assert review['changes'][0]['coexisting_groups'][0]['name']=='All volunteers'
    # Changing either contributing group must recognize the shared effective state.
    viewer.update(id=a['id'],version=a['version'],permissions=['roster','reports','pickup'])
    a,_=await save(ctx,url,viewer)
    async with _Session() as db:
        eu=await db.get(EventUser,ids[0]);cfg=await db.get(JuniorConfig,ctx.ids['event_a'])
        assert 'pickup' not in cfg.staff[eu.user_id]['permissions']
    teacher.update(id=b['id'],version=b['version'],archive=True);await save(ctx,url,teacher)
    async with _Session() as db:
        cfg=await db.get(JuniorConfig,ctx.ids['event_a']);assert cfg.staff[eu.user_id]['read_only']
    viewer.update(version=a['version'],archive=True);await save(ctx,url,viewer)
    async with _Session() as db:
        cfg=await db.get(JuniorConfig,ctx.ids['event_a']);assert cfg.staff[eu.user_id]=='scanner'
        assert await db.scalar(select(func.count(Member.id)))==0
        assert await db.scalar(select(func.count(Message.id)))==0

@pytest.mark.asyncio
async def test_multiple_classroom_groups_update_archive_and_stale_review(ctx):
    url,root,ids=await fixture(ctx)
    first=group(ids,name='Morning room',kind='classroom',classrooms=['Group A']);a,_=await save(ctx,url,first)
    second=group(ids,name='Afternoon room',kind='classroom',classrooms=['Group B']);b,_=await save(ctx,url,second)
    async with _Session() as db:assert set((await db.get(Profile,ids[0])).classrooms)=={'Group A','Group B'}
    first.update(id=a['id'],version=a['version'],archive=True)
    token=(await ctx.client.post(url+'/preview',json=first)).json()['preview_token']
    second.update(id=b['id'],version=b['version'],classrooms=['Group A']);b,_=await save(ctx,url,second)
    assert (await ctx.client.post(url+'/save',json={**first,'preview_token':token})).status_code==409
    await save(ctx,url,first)
    async with _Session() as db:assert (await db.get(Profile,ids[0])).classrooms==['Group A']
    second.update(version=b['version'],archive=True);await save(ctx,url,second)
    async with _Session() as db:assert (await db.get(Profile,ids[0])).classrooms==['Group A']

@pytest.mark.asyncio
async def test_multiple_task_groups_keep_independent_work(ctx):
    url,root,ids=await fixture(ctx)
    a=group(ids,name='Morning duties',kind='task',tasks=['Count children']);g,_=await save(ctx,url,a)
    await save(ctx,url,group(ids,name='Evening duties',kind='task',tasks=['Count children','Check supplies']))
    ctx.login((await users(ids))[0]);mine=(await ctx.client.get(url+'/mine')).json();assert len(mine['groups'])==2 and len(mine['tasks'])==3
    ctx.login(ctx.ids['user_a']);a.update(id=g['id'],version=g['version'],archive=True);await save(ctx,url,a)
    ctx.login((await users(ids))[0]);assert len((await ctx.client.get(url+'/mine')).json()['tasks'])==2

@pytest.mark.asyncio
async def test_classroom_link_adds_access_atomically_and_keeps_independent_membership(ctx):
    url,root,ids=await fixture(ctx)
    a,_=await save(ctx,url,group([],name='Teachers',profile='classroom_staff'))
    # Starting without classrooms must still allow an assigned-room grant in this transaction.
    async with _Session() as db:
        p=await db.get(Profile,ids[0]);p.classrooms=[];await db.commit()
    body=group([ids[0]],kind='classroom',classrooms=['Group B'],linked_access_group_id=a['id'])
    g,review=await save(ctx,url,body)
    assert review['linked_access']['name']=='Teachers'
    assert review['linked_access']['changes'][0]['after']['grant']['scope']=='assigned'
    async with _Session() as db:
        p=await db.get(Profile,ids[0]);eu=await db.get(EventUser,ids[0]);cfg=await db.get(JuniorConfig,ctx.ids['event_a'])
        assert p.classrooms==['Group B'] and cfg.staff[eu.user_id]['permissions']==['attention','movements','roster']
        assert await db.scalar(select(func.count(Member.id)).where(Member.event_user_id==ids[0]))==2
        assert await db.scalar(select(func.count(Message.id)))==0
    # Exact retry must not create extra memberships.
    r=await ctx.client.post(url+'/save',json={**body,'preview_token':review['preview_token']});assert r.status_code==200 and r.json()['already_saved']
    # Removing the link does not revoke independently controlled access.
    body.update(id=g['id'],version=g['version'],linked_access_group_id=None)
    await save(ctx,url,body)
    async with _Session() as db:assert await db.scalar(select(func.count(Member.id)).where(Member.event_user_id==ids[0]))==2

@pytest.mark.asyncio
async def test_linked_access_rejects_stale_preview_and_invalid_target_without_partial_rooms(ctx):
    url,root,ids=await fixture(ctx)
    a,_=await save(ctx,url,group([],name='Teachers',profile='classroom_staff'))
    body=group(ids,kind='classroom',classrooms=['Group B'],linked_access_group_id=a['id'])
    review=(await ctx.client.post(url+'/preview',json=body)).json()
    await save(ctx,url,group([],id=a['id'],version=a['version'],name='Teachers',profile='viewer',scope='all',read_only=True))
    assert (await ctx.client.post(url+'/save',json={**body,'preview_token':review['preview_token']})).status_code==409
    async with _Session() as db:assert (await db.get(Profile,ids[0])).classrooms==['Group A']
    for target in ['missing', (await save(ctx,url,group([],name='Tasks',kind='task',tasks=['Check supplies'])))[0]['id']]:
        assert (await ctx.client.post(url+'/preview',json={**body,'linked_access_group_id':target})).status_code==422
