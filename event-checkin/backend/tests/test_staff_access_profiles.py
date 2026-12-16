import pytest
from sqlalchemy import select
from conftest import _Session
from app.models import EventUser, Membership, Event, User
from app.staff_permissions import access_profiles, access_profile_patch, validate_policy
from test_staff_feature_access import staff

def test_profiles_valid_and_viewer_readonly():
    assert len(access_profiles())==5
    manager=access_profile_patch('event_manager')
    assert manager['feature_permissions']['team']=='view'
    assert manager['feature_permissions']['tasks']=='manage'
    assert 'settings' not in manager['feature_permissions']
    for row in access_profiles(): validate_policy(row['feature_permissions'])
    p=access_profile_patch('viewer')
    assert p['access_level']=='view' and set(p['feature_permissions'].values())=={'view'}
    assert 'export' not in p['feature_permissions']

@pytest.mark.asyncio
async def test_preview_no_writes_and_save_no_org_escalation(ctx):
    u=await staff(ctx,{'guests':'manage'},role='staff');ctx.login(ctx.ids['user_a'])
    url=f"/api/events/{ctx.ids['event_a']}/members"
    before=(await ctx.client.get(url)).json()
    r=await ctx.client.get(url+'/access-profiles');assert r.status_code==200,r.text
    assert (await ctx.client.get(url)).json()==before
    version=next(row['updated_at'] for row in before if row['user']['id']==u.id)
    r=await ctx.client.patch(url+f'/{u.id}/permissions',json={'access_profile':'viewer','if_unmodified_since':version});assert r.status_code==200,r.text
    async with _Session() as db:
        eu=await db.scalar(select(EventUser).where(EventUser.user_id==u.id))
        assert eu.access_level=='view' and eu.feature_permissions==access_profile_patch('viewer')['feature_permissions']
        assert (await db.scalar(select(Membership).where(Membership.user_id==u.id))).role=='staff'
    ctx.login(u)
    assert (await ctx.client.post(f"/api/events/{ctx.ids['event_a']}/guests",json={'first_name':'Denied'})).status_code==403
    assert (await ctx.client.get(url+'/access-profiles')).status_code==403

@pytest.mark.asyncio
async def test_self_escalation_unknown_and_conflicting_role_blocked(ctx):
    u=await staff(ctx,{'team':'manage'});url=f"/api/events/{ctx.ids['event_a']}/members/{u.id}/permissions"
    assert (await ctx.client.patch(url,json={'access_profile':'event_admin'})).status_code==403
    ctx.login(ctx.ids['user_a'])
    for body in [{'access_profile':'bad'},{'access_profile':'viewer','feature_permissions':{'guests':'manage'}}]:
        r=await ctx.client.patch(url,json=body);assert r.status_code==422,r.text
    async with _Session() as db:assert (await db.scalar(select(EventUser).where(EventUser.user_id==u.id))).feature_permissions=={'team':'manage'}

@pytest.mark.asyncio
async def test_juniors_promotion_not_implicit(ctx):
    u=await staff(ctx,{'scanner':'manage'},role='staff')
    async with _Session() as db:
        event=await db.get(Event,ctx.ids['event_a']);event.junior_program_enabled=True;await db.commit()
    ctx.login(ctx.ids['user_a'])
    r=await ctx.client.patch(f"/api/events/{ctx.ids['event_a']}/members/{u.id}/permissions",json={'access_profile':'event_admin'});assert r.status_code==409,r.text

@pytest.mark.asyncio
async def test_invite_applies_before_email_and_preserves_reinvite(ctx,monkeypatch):
    from app.routers import events
    sent=[]
    async def email(event,user,role,inviter,db):
        eu=await db.scalar(select(EventUser).where(EventUser.user_id==user.id,EventUser.event_id==event.id));assert eu
        sent.append(dict(eu.feature_permissions));return 'accepted'
    monkeypatch.setattr(events,'_email_team_invitation',email);ctx.login(ctx.ids['user_a'])
    url=f"/api/events/{ctx.ids['event_a']}/org-members"
    for profile in ['checkin_staff','event_admin']:
        r=await ctx.client.post(url,json={'email':'profile@example.com','access_profile':profile});assert r.status_code==201,r.text
    assert sent==[{'scanner':'manage'},{'scanner':'manage'}]
    r=await ctx.client.post(url,json={'email':'bad-profile@example.com','access_profile':'bad'});assert r.status_code==422,r.text
    async with _Session() as db:assert await db.scalar(select(User).where(User.email=='bad-profile@example.com')) is None

@pytest.mark.asyncio
async def test_profile_save_rejects_stale_version_and_other_org(ctx):
    u=await staff(ctx,{'scanner':'manage'},role='staff');ctx.login(ctx.ids['user_a'])
    url=f"/api/events/{ctx.ids['event_a']}/members/{u.id}/permissions"
    r=await ctx.client.patch(url,json={'access_profile':'viewer','if_unmodified_since':'2001-01-01T00:00:00'})
    assert r.status_code==409,r.text
    async with _Session() as db: assert (await db.scalar(select(EventUser).where(EventUser.user_id==u.id))).feature_permissions=={'scanner':'manage'}
    ctx.login(ctx.ids['user_b'])
    r=await ctx.client.get(f"/api/events/{ctx.ids['event_a']}/members/access-profiles")
    assert r.status_code in (403,404),r.text

@pytest.mark.asyncio
async def test_manager_can_assign_tasks_without_managing_team(ctx):
    p=access_profile_patch('event_manager')
    await staff(ctx,p['feature_permissions'],role=p['event_role'])
    base=f"/api/events/{ctx.ids['event_a']}"
    r=await ctx.client.get(base+'/members');assert r.status_code==200,r.text
    r=await ctx.client.post(base+'/tasks',json={'title':'Prepare welcome desk'});assert r.status_code==201,r.text
    r=await ctx.client.post(base+'/members',json={'user_id':ctx.ids['user_a'].id});assert r.status_code==403,r.text
