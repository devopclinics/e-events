import uuid
import pytest
from sqlalchemy import select,func
from conftest import _Session
from app.junior_models import JuniorMovement,JuniorChild,JuniorConfig
from test_junior_programme import setup,child,drop,act
from test_junior_permissions import invite

async def enable(ctx,root):
 r=await ctx.client.put(root+'/dropoff-classroom-receipt',json={'enabled':True,'expected_enabled':False})
 assert r.status_code==200,r.text

@pytest.mark.asyncio
async def test_dropoff_records_assigned_classroom_once_and_replay_is_safe(ctx):
 root=await setup(ctx);c=await child(ctx,root);await enable(ctx,root)
 body={'request_id':str(uuid.uuid4()),'version':c['version'],'action':'dropoff','adult_name':'Parent','relationship':'parent','identity_checked':True,'allergy':False,'accommodation':False,'screening_wristband_assigned':True}
 path=root+'/children/'+c['id']+'/actions'
 r=await ctx.client.post(path,json=body);assert r.status_code==200,r.text
 assert r.json()['location']=='classroom' and r.json()['classroom']=='Group A'
 assert (await ctx.client.post(path,json=body)).json()['location']=='classroom'
 async with _Session() as db:
  moves=(await db.scalars(select(JuniorMovement).where(JuniorMovement.child_id==c['id'],JuniorMovement.action.in_(['dropoff','classroom'])))).all()
  assert len(moves)==2 and len({m.request_id for m in moves})==2
  assert {m.action:m.to_location for m in moves}=={'dropoff':'reception','classroom':'classroom'}

@pytest.mark.asyncio
@pytest.mark.parametrize('answers,expected',[
 ({'allergy':True,'accommodation':False,'screening_wristband_assigned':True},'support_desk'),
 ({'allergy':False,'accommodation':True,'screening_wristband_assigned':True},'support_desk'),
 ({'allergy':False,'accommodation':False,'screening_wristband_assigned':False},'reception'),
 ({'allergy':None,'accommodation':False,'screening_wristband_assigned':True},'reception'),
])
async def test_pending_screening_or_bands_never_auto_enters_class(ctx,answers,expected):
 root=await setup(ctx);c=await child(ctx,root);await enable(ctx,root)
 c=await act(ctx,root,c,'dropoff',adult_name='Parent',relationship='parent',identity_checked=True,**answers)
 assert c['location']==expected
 async with _Session() as db:assert not await db.scalar(select(JuniorMovement.id).where(JuniorMovement.child_id==c['id'],JuniorMovement.action=='classroom'))

@pytest.mark.asyncio
async def test_setting_off_preserves_existing_dropoff(ctx):
 root=await setup(ctx);c=await child(ctx,root);assert not (await ctx.client.get(root+'/config')).json()['dropoff_classroom_receipt_enabled']
 assert (await drop(ctx,root,c))['location']=='reception'

@pytest.mark.asyncio
async def test_setting_requires_admin_and_expected_previous_value(ctx):
 root=await setup(ctx);await enable(ctx,root)
 assert (await ctx.client.put(root+'/dropoff-classroom-receipt',json={'enabled':False,'expected_enabled':False})).status_code==409
 user,_=await invite(ctx,root,permissions=['dropoff','movements']);ctx.login(user)
 assert (await ctx.client.put(root+'/dropoff-classroom-receipt',json={'enabled':False,'expected_enabled':True})).status_code==403

@pytest.mark.asyncio
async def test_missing_room_and_insufficient_permission_do_not_record_dropoff(ctx):
 root=await setup(ctx);c=await child(ctx,root);await enable(ctx,root)
 user,_=await invite(ctx,root,permissions=['dropoff']);ctx.login(user)
 await act(ctx,root,c,'dropoff',expected=403,adult_name='Parent',relationship='parent',identity_checked=True,allergy=False,accommodation=False,screening_wristband_assigned=True)
 ctx.login(ctx.ids['user_a'])
 async with _Session() as db:
  row=await db.get(JuniorChild,c['id']);row.classroom='';await db.commit()
 await act(ctx,root,c,'dropoff',expected=409,adult_name='Parent',relationship='parent',identity_checked=True,allergy=False,accommodation=False,screening_wristband_assigned=True)
 async with _Session() as db:assert not await db.scalar(select(JuniorMovement.id).where(JuniorMovement.child_id==c['id'],JuniorMovement.action=='dropoff'))

@pytest.mark.asyncio
async def test_inline_support_clearance_can_complete_classroom_handover(ctx):
 root=await setup(ctx);c=await child(ctx,root);await enable(ctx,root)
 c=await act(ctx,root,c,'dropoff',adult_name='Parent',relationship='parent',identity_checked=True,allergy=True,accommodation=False,screening_wristband_assigned=True,allergy_handling='complete_here',allergy_notes='Reviewed by qualified support staff',allergy_wristband_assigned=True)
 assert c['location']=='classroom' and c['allergy_cleared']
