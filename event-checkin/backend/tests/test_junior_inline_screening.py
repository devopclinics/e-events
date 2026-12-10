import uuid
from datetime import datetime,timedelta
import pytest
from sqlalchemy import select,func
from conftest import _Session
from app.models import Guest
from app.junior_models import JuniorChild,JuniorMovement,JuniorNotification
from test_junior_programme import setup,child,act
from test_junior_permissions import invite
from test_junior_screening import form_answer

def fields(allergy=True,accommodation=True):
    data={'allergy':allergy,'accommodation':accommodation,'screening_wristband_assigned':True}
    for key,value in [('allergy',allergy),('accommodation',accommodation)]:
        if value:data.update({key+'_handling':'complete_here',key+'_wristband_assigned':True,key+'_notes':'PRIVATE '+key+' details reviewed today'})
    return data
async def admit(ctx,root,c,**data):return await act(ctx,root,c,'dropoff',adult_name='Parent',relationship='parent',identity_checked=True,**data)

@pytest.mark.asyncio
@pytest.mark.parametrize('allergy,accommodation',[(False,False),(True,False),(False,True),(True,True)])
async def test_authorized_staff_complete_screening_and_all_bands_in_one_handoff(ctx,allergy,accommodation):
    root=await setup(ctx);c=await child(ctx,root);c=await admit(ctx,root,c,**fields(allergy,accommodation))
    assert c['location']=='reception' and c['allergy']==allergy and c['accommodation']==accommodation
    assert c['allergy_cleared']==allergy and c['accommodation_cleared']==accommodation and c['screening_wristband_assigned']
    async with _Session() as db:
        movement=await db.scalar(select(JuniorMovement).where(JuniorMovement.child_id==c['id'],JuniorMovement.action=='dropoff'))
        assert movement.wristbands=={'screening':True,'allergy':allergy,'accommodation':accommodation} and movement.actor_id==ctx.ids['user_a'].id
        notices=(await db.scalars(select(JuniorNotification).where(JuniorNotification.movement_id==movement.id))).all()
        assert all('PRIVATE' not in n.body for n in notices)
    c=await act(ctx,root,c,'classroom');assert c['location']=='classroom'

@pytest.mark.asyncio
async def test_referral_is_optional_and_blocks_only_the_unresolved_need(ctx):
    root=await setup(ctx);c=await child(ctx,root);data=fields(True,False);data.update(accommodation=True,accommodation_handling='refer')
    c=await admit(ctx,root,c,**data)
    assert c['allergy_cleared'] and not c['accommodation_cleared'] and c['location']=='support_desk'
    await act(ctx,root,c,'classroom',expected=409)
    c=await act(ctx,root,c,'clear_accommodation',notes='Support team completed review',wristband_assigned=True)
    c=await act(ctx,root,c,'classroom');assert c['location']=='classroom'

@pytest.mark.asyncio
@pytest.mark.parametrize('missing',['allergy_notes','allergy_wristband_assigned','accommodation_notes','accommodation_wristband_assigned'])
async def test_incomplete_resolution_does_not_partially_admit_child(ctx,missing):
    root=await setup(ctx);c=await child(ctx,root);data=fields();data.pop(missing)
    async with _Session() as db:before=await db.scalar(select(func.count()).select_from(JuniorMovement).where(JuniorMovement.child_id==c['id']))
    await act(ctx,root,c,'dropoff',expected=400,adult_name='Parent',relationship='parent',identity_checked=True,**data)
    async with _Session() as db:
        row=await db.get(JuniorChild,c['id']);g=await db.get(Guest,c['guest_id']);assert row.location=='not_arrived' and row.version==c['version'] and not g.admitted
        assert await db.scalar(select(func.count()).select_from(JuniorMovement).where(JuniorMovement.child_id==c['id']))==before

@pytest.mark.asyncio
async def test_checkin_permission_does_not_grant_medical_review_or_note_access(ctx):
    root=await setup(ctx);c=await child(ctx,root);vol,_=await invite(ctx,root,permissions=['checkin']);ctx.login(vol)
    await act(ctx,root,c,'dropoff',expected=403,adult_name='Parent',relationship='parent',identity_checked=True,**fields())
    ctx.login(ctx.ids['user_a']);c=await admit(ctx,root,c,**fields());ctx.login(vol)
    detail=(await ctx.client.get(root+'/children/'+c['id'])).json()
    assert detail['allergy'] and detail['allergy_cleared'] and 'allergy_notes' not in detail and 'PRIVATE' not in str(detail) and 'details' not in detail['screening_profile']['allergy']

@pytest.mark.asyncio
async def test_old_clients_keep_the_referral_flow(ctx):
    root=await setup(ctx);c=await child(ctx,root);c=await admit(ctx,root,c,allergy=True,accommodation=True,screening_wristband_assigned=True)
    assert c['location']=='support_desk' and not c['allergy_cleared'] and not c['accommodation_cleared']

@pytest.mark.asyncio
async def test_existing_screening_can_complete_both_needs_in_one_save(ctx):
    root=await setup(ctx);c=await child(ctx,root);c=await admit(ctx,root,c,allergy=True,accommodation=True,screening_wristband_assigned=True)
    c=await act(ctx,root,c,'screening',**fields());assert c['location']=='reception' and c['allergy_cleared'] and c['accommodation_cleared']
    c=await act(ctx,root,c,'classroom');assert c['location']=='classroom'

@pytest.mark.asyncio
async def test_inline_notes_take_precedence_over_older_registration(ctx):
    root=await setup(ctx);c=await child(ctx,root);await form_answer(ctx,root,c,{'allergies':'Older registration note','support':'Older support note'},date=datetime.utcnow()-timedelta(hours=1))
    c=await admit(ctx,root,c,**fields());detail=(await ctx.client.get(root+'/children/'+c['id'])).json()
    assert detail['screening_profile']['allergy']['details']=='PRIVATE allergy details reviewed today' and detail['screening_profile']['accommodation']['details']=='PRIVATE accommodation details reviewed today'

@pytest.mark.asyncio
async def test_no_answer_cannot_record_an_additional_band(ctx):
    root=await setup(ctx);c=await child(ctx,root);data=fields();data['allergy']=False
    await act(ctx,root,c,'dropoff',expected=400,adult_name='Parent',relationship='parent',identity_checked=True,**data)

@pytest.mark.asyncio
async def test_repeated_confirmation_does_not_create_another_handoff(ctx):
    root=await setup(ctx);c=await child(ctx,root);payload={'request_id':str(uuid.uuid4()),'version':c['version'],'action':'dropoff','adult_name':'Parent','relationship':'parent','identity_checked':True,**fields()}
    for _ in range(2):
        r=await ctx.client.post(root+'/children/'+c['id']+'/actions',json=payload);assert r.status_code==200,r.text
    async with _Session() as db:assert await db.scalar(select(func.count()).select_from(JuniorMovement).where(JuniorMovement.child_id==c['id'],JuniorMovement.action=='dropoff'))==1
