"""Exercise the rename transaction through the same authenticated API as Settings."""
from datetime import datetime,timedelta
import uuid
import pytest
from sqlalchemy import select,func
from conftest import _Session
from test_junior_programme import setup,child
from test_junior_team import add,person,shifts
from app.models import Event,EventTeamGroup,EventTeamGroupMember,Guest
from app.junior_models import (JuniorChild,JuniorConfig,JuniorVolunteerProfile,JuniorVolunteerShift,
    JuniorScheduleState,JuniorAudit,JuniorMovement,JuniorVolunteerNotice,JuniorVolunteerMessage)


def changes(*pairs):return [{'source':a,'target':b,'merge_empty':merge} for a,b,merge in pairs]
async def preview(ctx,root,rows):
    r=await ctx.client.post(root+'/classrooms/rename/preview',json={'changes':rows});assert r.status_code==200,r.text;return r.json()
async def apply(ctx,root,rows,p,request_id=None):
    return await ctx.client.post(root+'/classrooms/rename/apply',json={'changes':rows,'fingerprint':p['fingerprint'],'request_id':request_id or str(uuid.uuid4())})


@pytest.mark.asyncio
async def test_rename_updates_linked_assignments_atomically_and_is_retryable(ctx):
    root=await setup(ctx);c=await child(ctx,root);team,_=await add(ctx,root,[person()],notify_email=False);eu=team['event_user_ids'][0]
    ss,_=await shifts(ctx,root,[eu],minutes_before=[],reminders_enabled=False,notify_email=False)
    sid=ss[0]['id']
    async with _Session() as db:
        cfg=await db.get(JuniorConfig,ctx.ids['event_a']);cfg.classrooms=['Group A','Group B','Empty duplicate']
        event=await db.get(Event,cfg.event_id);event.setup_preferences={**(event.setup_preferences or {}),'junior_programme':{'revision':2,'groups':[{'key':'A','age_groups':['2'],'classrooms':['Group A','Empty duplicate']}]}}
        group=EventTeamGroup(event_id=event.id,domain='junior',kind='classroom',name='Teachers',definition={'classrooms':['Group A']},last_preview_token='old');db.add(group);await db.flush()
        member=EventTeamGroupMember(event_id=event.id,group_id=group.id,event_user_id=eu,domain='junior',kind='classroom',baseline={'classrooms':['Group A']},applied={'classrooms':['Group A']});db.add(member)
        shift=await db.get(JuniorVolunteerShift,sid)
        history=JuniorVolunteerShift(event_id=event.id,event_user_id=eu,station='Past',request_key='past',updated_by=ctx.ids['user_a'].id,starts_at=datetime.utcnow()-timedelta(days=2),ends_at=datetime.utcnow()-timedelta(days=1),plan={'classroom':'Group A'},enabled=True,checked_in_at=datetime.utcnow()-timedelta(days=2),checked_out_at=datetime.utcnow()-timedelta(days=1));db.add(history)
        db.add(JuniorVolunteerNotice(event_id=event.id,shift_id=sid,generation=shift.version,due_at=datetime.utcnow()+timedelta(minutes=1),channel='email',status='paused',body='Old room label'))
        db.add(JuniorScheduleState(event_id=event.id,data={'draft_revision':3,'draft_rows':[{'row_id':'one','classroom':'Group A'}],'source_rows':[{'classroom':'Group A'}],'rows':[{'classroom':'Group A'}],'applied':{'one:'+eu:{'id':sid,'version':shift.version}},'connection':{'secret':'preserved'}}))
        await db.commit();gid=group.id;mid=member.id;hid=history.id
        before_children={k:v for k,v in vars(await db.get(JuniorChild,c['id'])).items() if not k.startswith('_') and k not in ('classroom','version','updated_at')}
        guests=await db.scalar(select(func.count(Guest.id)));movements=await db.scalar(select(func.count(JuniorMovement.id)));messages=await db.scalar(select(func.count(JuniorVolunteerMessage.id)))
    rows=changes(('Group A','Empty duplicate',True),('Group B','Congress II — Special accommodation',False))
    p=await preview(ctx,root,rows);assert p['counts']=={'children':1,'staff_profiles':1,'future_shifts':1,'team_groups':1,'team_memberships':1,'inventory_locations':0};assert p['blockers']==[]
    async with _Session() as db:assert (await db.get(JuniorChild,c['id'])).classroom=='Group A'
    rid=str(uuid.uuid4());r=await apply(ctx,root,rows,p,rid);assert r.status_code==200,r.text
    assert (await apply(ctx,root,rows,p,rid)).json()==r.json()
    async with _Session() as db:
        cfg=await db.get(JuniorConfig,ctx.ids['event_a']);assert cfg.classrooms==['Empty duplicate','Congress II — Special accommodation']
        ch=await db.get(JuniorChild,c['id']);assert ch.classroom=='Empty duplicate' and ch.version==c['version']+1
        assert {k:getattr(ch,k) for k in before_children}==before_children
        assert (await db.get(JuniorVolunteerProfile,eu)).classrooms==['Empty duplicate']
        assert (await db.get(JuniorVolunteerShift,sid)).plan['classroom']=='Empty duplicate'
        assert (await db.get(JuniorVolunteerShift,hid)).plan['classroom']=='Group A'
        assert (await db.get(EventTeamGroup,gid)).definition['classrooms']==['Empty duplicate']
        assert (await db.get(EventTeamGroup,gid)).last_preview_token is None
        member=await db.get(EventTeamGroupMember,mid);assert member.baseline==member.applied=={'classrooms':['Empty duplicate']}
        state=(await db.get(JuniorScheduleState,cfg.event_id)).data
        assert state['draft_rows'][0]['classroom']=='Empty duplicate' and state['connection']=={'secret':'preserved'} and state['draft_revision']==4
        assert state['applied']['one:'+eu]['version']==2
        notice=await db.scalar(select(JuniorVolunteerNotice).where(JuniorVolunteerNotice.shift_id==sid));assert notice.generation==2 and notice.status=='paused' and notice.body is None
        event=await db.get(Event,cfg.event_id);assert event.setup_preferences['junior_programme']['groups'][0]['classrooms']==['Empty duplicate']
        from app.services.junior_room_renames import canonical_rows
        assert canonical_rows(event,[{'classroom':'Group A'}])==[{'classroom':'Empty duplicate'}]
        assert await db.scalar(select(func.count(Guest.id)))==guests and await db.scalar(select(func.count(JuniorMovement.id)))==movements and await db.scalar(select(func.count(JuniorVolunteerMessage.id)))==messages
        assert await db.scalar(select(func.count(JuniorAudit.id)).where(JuniorAudit.action=='classrooms_renamed'))==1


@pytest.mark.asyncio
async def test_stale_preview_rejects_every_change(ctx):
    root=await setup(ctx);c=await child(ctx,root);rows=changes(('Group A','Congress I',False),('Group B','Congress II',False));p=await preview(ctx,root,rows)
    async with _Session() as db:
        ch=await db.get(JuniorChild,c['id']);ch.version+=1;await db.commit()
    r=await apply(ctx,root,rows,p);assert r.status_code==409,r.text
    async with _Session() as db:
        assert (await db.get(JuniorConfig,ctx.ids['event_a'])).classrooms==['Group A','Group B']
        assert (await db.get(JuniorChild,c['id'])).classroom=='Group A'


@pytest.mark.asyncio
async def test_occupied_room_preview_explains_blocker_and_apply_refuses(ctx):
    root=await setup(ctx);c=await child(ctx,root)
    async with _Session() as db:
        ch=await db.get(JuniorChild,c['id']);ch.location='classroom';await db.commit()
    rows=changes(('Group A','Congress I',False));p=await preview(ctx,root,rows);assert any('pickup' in b for b in p['blockers'])
    assert (await apply(ctx,root,rows,p)).status_code==409


@pytest.mark.asyncio
async def test_merge_requires_explicit_empty_destination_and_unique_names(ctx):
    root=await setup(ctx);await child(ctx,root)
    for rows in [changes(('Group B','Group A',False)),changes(('Group B','Group A',True)),changes(('Group A','One',False),('Group B','one',False)),changes(('Group A','Group B',True),('Group B','Group A',True))]:
        r=await ctx.client.post(root+'/classrooms/rename/preview',json={'changes':rows});assert r.status_code in (400,409),r.text
    async with _Session() as db:assert (await db.get(JuniorConfig,ctx.ids['event_a'])).classrooms==['Group A','Group B']


@pytest.mark.asyncio
async def test_only_event_admin_can_preview_or_apply(ctx):
    root=await setup(ctx);team,_=await add(ctx,root);rows=changes(('Group A','Congress I',False));p=await preview(ctx,root,rows)
    from test_junior_team import users
    ctx.login((await users(team['event_user_ids']))[0]);assert (await ctx.client.post(root+'/classrooms/rename/preview',json={'changes':rows})).status_code==403;assert (await apply(ctx,root,rows,p)).status_code==403
    ctx.login(ctx.ids['user_b']);assert (await ctx.client.post(root+'/classrooms/rename/preview',json={'changes':rows})).status_code==404;assert (await apply(ctx,root,rows,p)).status_code==404


@pytest.mark.asyncio
async def test_old_schedule_labels_remain_canonical_in_preparation_drafts_and_apply(ctx):
    from test_junior_schedule import row
    root=await setup(ctx);await add(ctx,root,notify_email=False)
    rows=changes(('Group A','Congress I',False));p=await preview(ctx,root,rows);r=await apply(ctx,root,rows,p);assert r.status_code==200,r.text
    source=[row('one@example.com',classroom='Group A')]
    r=await ctx.client.post(root+'/team/schedule/prepare-classrooms',json={'rows':source});assert r.status_code==200,r.text;assert r.json()['classrooms_added']==0
    r=await ctx.client.put(root+'/team/schedule/draft',json={'rows':source,'expected_revision':0});assert r.status_code==200,r.text
    p=await ctx.client.post(root+'/team/schedule/preview',json={'rows':source});assert p.status_code==200,p.text;assert p.json()['issues']==0 and p.json()['rows'][0]['row']['classroom']=='Congress I'
    r=await ctx.client.post(root+'/team/schedule/apply',json={'rows':source,'fingerprint':p.json()['fingerprint']});assert r.status_code==200,r.text
    async with _Session() as db:
        assert (await db.scalar(select(JuniorVolunteerShift))).plan['classroom']=='Congress I'
        state=(await db.get(JuniorScheduleState,ctx.ids['event_a'])).data
        assert state['draft_rows'][0]['classroom']=='Congress I' and state['rows'][0]['classroom']=='Congress I'
        assert (await db.get(JuniorConfig,ctx.ids['event_a'])).classrooms==['Congress I','Group B']
    rows=changes(('Congress I','Main room',False));p=await preview(ctx,root,rows);assert (await apply(ctx,root,rows,p)).status_code==200
    async with _Session() as db:assert (await db.get(Event,ctx.ids['event_a'])).setup_preferences['junior_classroom_aliases']=={'Group A':'Main room','Congress I':'Main room'}


@pytest.mark.asyncio
async def test_open_staff_attendance_and_inflight_reminders_block_rename(ctx):
    root=await setup(ctx);team,_=await add(ctx,root,notify_email=False);ss,_=await shifts(ctx,root,team['event_user_ids'],minutes_before=[],reminders_enabled=False,notify_email=False);sid=ss[0]['id']
    async with _Session() as db:
        s=await db.get(JuniorVolunteerShift,sid);s.checked_in_at=datetime.utcnow();await db.commit()
    rows=changes(('Group A','New room',False));p=await preview(ctx,root,rows);assert any('handover' in b for b in p['blockers']);assert (await apply(ctx,root,rows,p)).status_code==409
    async with _Session() as db:
        s=await db.get(JuniorVolunteerShift,sid);s.checked_in_at=None
        db.add(JuniorVolunteerNotice(event_id=ctx.ids['event_a'],shift_id=sid,generation=s.version,due_at=datetime.utcnow(),channel='email',status='sending'));await db.commit()
    p=await preview(ctx,root,rows);assert any('reminder' in b for b in p['blockers']);assert (await apply(ctx,root,rows,p)).status_code==409
