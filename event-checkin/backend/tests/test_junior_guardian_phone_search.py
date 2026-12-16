import pytest
from sqlalchemy import select
from conftest import _Session
from app.junior_models import JuniorChild,JuniorContact,JuniorVolunteerProfile
from test_junior_programme import setup,child
from test_junior_permissions import invite
from test_junior_access_profiles import save

@pytest.mark.asyncio
async def test_guardian_phone_matches_siblings_without_exposing_contacts(ctx):
    root=await setup(ctx);a=await child(ctx,root,name='First junior');b=await child(ctx,root,name='Sibling')
    for q in ['(202) 555-0146','+1 202 555 0146','555-0146','0012025550146']:
        r=await ctx.client.get(root+'/children',params={'guardian_phone':q});assert r.status_code==200,r.text
        assert {c['id'] for c in r.json()}=={a['id'],b['id']}
        assert '+12025550146' not in r.text
        assert all('contacts' not in c and 'phone' not in c for c in r.json())
    r=await ctx.client.get(root+'/children',params={'guardian_phone':'999-9999'});assert r.status_code==200 and r.json()==[]
    assert (await ctx.client.get(root+'/children',params={'guardian_phone':'12'})).status_code==422

@pytest.mark.asyncio
async def test_guardian_lookup_respects_assigned_classrooms_and_roles(ctx):
    root=await setup(ctx);a=await child(ctx,root,name='Allowed');b=await child(ctx,root,name='Outside room');user,eid=await invite(ctx,root)
    async with _Session() as db:
        (await db.get(JuniorChild,b['id'])).classroom='Group B'
        (await db.get(JuniorVolunteerProfile,eid)).classrooms=['Group A'];await db.commit()
    r=await save(ctx,root,eid,'classroom_staff',scope='assigned');assert r.status_code==200,r.text
    ctx.login(user);r=await ctx.client.get(root+'/children',params={'guardian_phone':'2025550146'});assert r.status_code==200,r.text
    assert [c['id'] for c in r.json()]==[a['id']]
    ctx.login(ctx.ids['user_b']);assert (await ctx.client.get(root+'/children',params={'guardian_phone':'2025550146'})).status_code in (403,404)
    r=await save(ctx,root,eid,'viewer');assert r.status_code==200,r.text
    ctx.login(user);assert (await ctx.client.get(root+'/children')).status_code==200
    assert (await ctx.client.get(root+'/children',params={'guardian_phone':'2025550146'})).status_code==403
