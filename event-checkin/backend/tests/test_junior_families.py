import pytest
from sqlalchemy import select,func
from conftest import _Session
from app.models import Guest
from app.junior_models import JuniorMovement
from test_junior_programme import setup,child
from test_junior_permissions import invite

@pytest.mark.asyncio
async def test_family_search_groups_by_saved_guardian_not_shared_phone(ctx):
    root=await setup(ctx);first=await child(ctx,root,name='First Child');other=await child(ctx,root,guardian=False,name='Unrelated Child')
    response=await ctx.client.post(root+'/children/'+other['id']+'/contacts',json={'name':'Other Guardian','relationship':'parent','phone':'+12025550146','adult_verified':True,'pickup_authorized':True})
    assert response.status_code==201,response.text
    first=(await ctx.client.get(root+'/children/'+first['id'])).json()
    guardian_id=first['contacts'][0]['guardian_guest_id']
    response=await ctx.client.post(root+'/children',json={'name':'Second Child','age_group':'5–6','classroom':'Group A','guardian':{'guardian_guest_id':guardian_id,'name':'Maryam Yusuf','relationship':'parent','adult_verified':True,'pickup_authorized':True}})
    assert response.status_code==201,response.text
    search=await ctx.client.get(root+'/families',params={'q':'+12025550146'});assert search.status_code==200,search.text
    groups=search.json()['guardians'];assert len(groups)==2
    assert next(row for row in groups if row['id']==guardian_id)['child_count']==2
    assert '+12025550146' not in str(groups) and 'maryam@example.com' not in str(groups)
    family=(await ctx.client.get(root+'/families/'+guardian_id)).json()
    assert {row['name'] for row in family['children']}=={'First Child','Second Child'}
    assert all(row['family_contact']['id'] and 'screening_profile' in row for row in family['children'])
    assert (await ctx.client.get(root+'/families',params={'q':' '})).status_code in (400,422)
    async with _Session() as db:
        assert await db.scalar(select(func.count()).select_from(JuniorMovement).where(JuniorMovement.action.in_(['dropoff','convention_checkin'])))==0
        assert not (await db.get(Guest,first['guest_id'])).admitted
    ctx.login(ctx.ids['user_b']);assert (await ctx.client.get(root+'/families',params={'q':'Maryam'})).status_code==404

@pytest.mark.asyncio
async def test_family_access_requires_checkin_not_merely_inventory(ctx):
    root=await setup(ctx);await child(ctx,root);person,_=await invite(ctx,root,permissions=['inventory']);ctx.login(person)
    assert (await ctx.client.get(root+'/families',params={'q':'Maryam'})).status_code==403

@pytest.mark.asyncio
async def test_family_dropoff_keeps_child_contacts_checks_and_retries_separate(ctx):
    import uuid
    root=await setup(ctx);first=await child(ctx,root,name='First Child');first=(await ctx.client.get(root+'/children/'+first['id'])).json();guardian_id=first['contacts'][0]['guardian_guest_id']
    response=await ctx.client.post(root+'/children',json={'name':'Second Child','age_group':'5–6','classroom':'Group A','guardian':{'guardian_guest_id':guardian_id,'name':'Maryam Yusuf','relationship':'parent','adult_verified':True,'pickup_authorized':True}})
    assert response.status_code==201,response.text
    family=(await ctx.client.get(root+'/families/'+guardian_id)).json();one,two=family['children']
    body={'request_id':str(uuid.uuid4()),'action':'dropoff','version':one['version'],'contact_id':one['family_contact']['id'],'identity_checked':True,'allergy':False,'accommodation':False,'screening_wristband_assigned':True,'programme_date':one['today']}
    first_save=await ctx.client.post(root+'/children/'+one['id']+'/actions',json=body);assert first_save.status_code==200,first_save.text
    retry=await ctx.client.post(root+'/children/'+one['id']+'/actions',json=body);assert retry.status_code==200,retry.text
    wrong_contact={**body,'request_id':str(uuid.uuid4()),'version':two['version']}
    assert (await ctx.client.post(root+'/children/'+two['id']+'/actions',json=wrong_contact)).status_code==409
    missing_answer={**wrong_contact,'request_id':str(uuid.uuid4()),'contact_id':two['family_contact']['id'],'allergy':True,'allergy_handling':'complete_here'}
    assert (await ctx.client.post(root+'/children/'+two['id']+'/actions',json=missing_answer)).status_code==400
    async with _Session() as db:
        assert await db.scalar(select(func.count()).select_from(JuniorMovement).where(JuniorMovement.child_id==one['id'],JuniorMovement.action=='dropoff'))==1
        assert await db.scalar(select(func.count()).select_from(JuniorMovement).where(JuniorMovement.child_id==two['id'],JuniorMovement.action=='dropoff'))==0
