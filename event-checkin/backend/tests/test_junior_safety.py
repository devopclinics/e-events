import pytest
from conftest import _Session
from app.models import Event,Guest
from app.junior_models import JuniorChild
from test_junior_programme import setup,child,drop,act
from test_junior_team import add,shifts

async def disable(ctx,root,route):
    if route=='features':return await ctx.client.patch(root.removesuffix('/junior')+'/features',json={'junior_program_enabled':False})
    return await ctx.client.put(root+'/config',json={'enabled':False,'classrooms':['Group A','Group B']})

@pytest.mark.asyncio
@pytest.mark.parametrize('route',['features','config'])
@pytest.mark.parametrize('location',['reception','support_desk','classroom','clinic','other','outing'])
async def test_active_or_overnight_custody_blocks_both_disable_paths(ctx,route,location):
    root=await setup(ctx);c=await child(ctx,root);c=await drop(ctx,root,c)
    async with _Session() as db:
        record=await db.get(JuniorChild,c['id']);record.location=location;record.programme_date='2000-01-01';await db.commit()
    response=await disable(ctx,root,route)
    assert response.status_code==409,response.text
    assert 'custody' in response.json()['detail']
    assert (await ctx.client.get(root+'/config')).json()['enabled'] is True
    async with _Session() as db:assert (await db.get(JuniorChild,c['id'])).location==location

@pytest.mark.asyncio
@pytest.mark.parametrize('target',['child','guardian'])
async def test_legacy_disabled_flag_cannot_bypass_live_deletion_guard(ctx,target):
    root=await setup(ctx);c=await child(ctx,root);c=await drop(ctx,root,c)
    contact=(await ctx.client.get(root+'/children/'+c['id'])).json()['contacts'][0]
    guest_id=c['guest_id'] if target=='child' else contact['guardian_guest_id']
    async with _Session() as db:
        event=await db.get(Event,ctx.ids['event_a']);event.junior_program_enabled=False;await db.commit()
    response=await ctx.client.delete(root.removesuffix('/junior')+'/guests/'+guest_id)
    assert response.status_code==409,response.text
    async with _Session() as db:assert await db.get(Guest,guest_id)
    response=await ctx.client.patch(root.removesuffix('/junior')+'/features',json={'junior_program_enabled':True})
    assert response.status_code==200,response.text
    assert (await ctx.client.get(root+'/children/'+c['id'])).json()['location']=='reception'

@pytest.mark.asyncio
@pytest.mark.parametrize('route',['features','config'])
async def test_disable_after_pickup_preserves_records_and_can_reenable(ctx,route):
    root=await setup(ctx);c=await child(ctx,root);c=await drop(ctx,root,c)
    contact=(await ctx.client.get(root+'/children/'+c['id'])).json()['contacts'][0]
    c=await act(ctx,root,c,'release',contact_id=contact['id'],identity_checked=True)
    before=(await ctx.client.get(root+'/children/'+c['id'])).json()
    assert (await disable(ctx,root,route)).status_code==200
    assert (await ctx.client.patch(root.removesuffix('/junior')+'/features',json={'junior_program_enabled':True})).status_code==200
    after=(await ctx.client.get(root+'/children/'+c['id'])).json()
    assert after['location']=='released' and after['history']==before['history']

@pytest.mark.asyncio
@pytest.mark.parametrize('route',['features','config'])
async def test_active_shift_blocks_disable_without_children(ctx,route):
    root=await setup(ctx);team,_=await add(ctx,root,notify_email=False);roster,_=await shifts(ctx,root,team['event_user_ids'])
    result=await ctx.client.post(root+'/team/shifts/'+roster[0]['id']+'/checkin',json={'version':1,'physically_present':True})
    assert result.status_code==200,result.text
    response=await disable(ctx,root,route)
    assert response.status_code==409 and 'volunteer' in response.json()['detail']

@pytest.mark.asyncio
@pytest.mark.parametrize('route',['features','config'])
async def test_pending_handover_must_be_resolved_even_after_empty_shifts_finish(ctx,route):
    from test_junior_team import person,key
    root=await setup(ctx);team,_=await add(ctx,root,[person(),person('second@example.com')],notify_email=False)
    roster,_=await shifts(ctx,root,team['event_user_ids'])
    for shift in roster:
        r=await ctx.client.post(root+'/team/shifts/'+shift['id']+'/checkin',json={'version':1,'physically_present':True})
        assert r.status_code==200,r.text
    r=await ctx.client.post(root+'/team/handovers',json={'request_id':key(),'from_shift_id':roster[0]['id'],'to_shift_id':roster[1]['id'],'from_version':1,'to_version':1,'headcount':0,'counts_confirmed':True,'open_movements_reviewed':True})
    assert r.status_code==201,r.text
    hand=r.json()
    for shift in roster:
        r=await ctx.client.post(root+'/team/shifts/'+shift['id']+'/checkout',json={'version':1,'physically_present':True})
        assert r.status_code==200,r.text
    assert (await disable(ctx,root,route)).status_code==409
    r=await ctx.client.post(root+'/team/handovers/'+hand['id']+'/cancel',json={'version':hand['version'],'reason':'Empty room rehearsal completed'})
    assert r.status_code==200,r.text
    assert (await disable(ctx,root,route)).status_code==200
