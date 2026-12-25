import uuid
import pytest
from sqlalchemy import select,func
from conftest import _Session
from app.models import Event,Guest
from app.junior_models import JuniorChild,JuniorContact,JuniorMovement,JuniorAudit
from app.services import junior_guests as shared
from test_junior_programme import setup,child,drop,act
from test_junior_permissions import invite

async def saved_parent(ctx):
 root=await setup(ctx);c=await drop(ctx,root,await child(ctx,root))
 async with _Session() as db:
  contact=await db.scalar(select(JuniorContact).where(JuniorContact.child_id==c['id']));event=await db.get(Event,ctx.ids['event_a']);kid=await db.get(JuniorChild,c['id'])
  shared.set_authorization(event,kid,contact.guardian_guest_id,contact.relationship,False)
  contact.pickup_authorized=False;contact.adult_verified=False;contact.notify=False
  cid=contact.id;await db.commit()
 return root,c,cid

def pickup(c,cid,**changes):return {'request_id':str(uuid.uuid4()),'version':c['version'],'action':'release','contact_id':cid,'identity_checked':True,'verify_existing_collector':True,'collector_adult_verified':True,'collector_authorization_confirmed':True,**changes}

@pytest.mark.asyncio
async def test_saved_guardian_verified_and_released_atomically_without_retyping_or_duplicate(ctx):
 root,c,cid=await saved_parent(ctx);body=pickup(c,cid);path=root+'/children/'+c['id']+'/actions'
 async with _Session() as db:before=await db.scalar(select(func.count()).select_from(Guest))
 response=await ctx.client.post(path,json=body);assert response.status_code==200,response.text;assert response.json()['location']=='released'
 assert (await ctx.client.post(path,json=body)).status_code==200
 async with _Session() as db:
  contact=await db.get(JuniorContact,cid);assert contact.adult_verified and contact.pickup_authorized and contact.name=='Maryam Yusuf' and contact.phone=='+12025550146' and not contact.notify
  assert await db.scalar(select(func.count()).select_from(Guest))==before
  assert await db.scalar(select(func.count()).select_from(JuniorContact).where(JuniorContact.child_id==c['id']))==1
  moves=(await db.scalars(select(JuniorMovement).where(JuniorMovement.child_id==c['id'],JuniorMovement.action=='release'))).all();assert len(moves)==1 and moves[0].contact_id==cid and moves[0].adult_name=='Maryam Yusuf'
  assert await db.scalar(select(JuniorAudit.id).where(JuniorAudit.action=='collector_authorized_at_pickup'))

@pytest.mark.asyncio
@pytest.mark.parametrize('patch',[{'identity_checked':False},{'collector_adult_verified':False},{'collector_authorization_confirmed':False}])
async def test_each_physical_verification_is_required_without_partial_authorization(ctx,patch):
 root,c,cid=await saved_parent(ctx);response=await ctx.client.post(root+'/children/'+c['id']+'/actions',json=pickup(c,cid,**patch));assert response.status_code==400,response.text
 async with _Session() as db:
  contact=await db.get(JuniorContact,cid);assert not contact.adult_verified and not contact.pickup_authorized
  assert (await db.get(JuniorChild,c['id'])).location=='reception'

@pytest.mark.asyncio
async def test_verifying_saved_guardian_requires_contact_edit_permission(ctx):
 root,c,cid=await saved_parent(ctx);user,_=await invite(ctx,root,permissions=['pickup']);ctx.login(user)
 response=await ctx.client.post(root+'/children/'+c['id']+'/actions',json=pickup(c,cid));assert response.status_code==403
 response=await ctx.client.post(root+'/children/'+c['id']+'/actions',json=pickup(c,cid,verify_existing_collector=False));assert response.status_code==409

@pytest.mark.asyncio
async def test_away_child_and_stale_version_do_not_authorize_guardian(ctx):
 root,c,cid=await saved_parent(ctx);c=await act(ctx,root,c,'clinic',adult_name='Staff')
 response=await ctx.client.post(root+'/children/'+c['id']+'/actions',json=pickup(c,cid));assert response.status_code==409
 c=await act(ctx,root,c,'return');response=await ctx.client.post(root+'/children/'+c['id']+'/actions',json=pickup(c,cid,version=c['version']-1));assert response.status_code==409
 async with _Session() as db:assert not (await db.get(JuniorContact,cid)).pickup_authorized

@pytest.mark.asyncio
async def test_wrong_child_contact_and_invalid_guardian_are_rejected(ctx):
 root,c,cid=await saved_parent(ctx);other=await child(ctx,root,name='Other child');other=await drop(ctx,root,other)
 response=await ctx.client.post(root+'/children/'+other['id']+'/actions',json=pickup(other,cid));assert response.status_code==409
 async with _Session() as db:
  contact=await db.get(JuniorContact,cid);guardian=await db.get(Guest,contact.guardian_guest_id);guardian.is_junior=True;await db.commit()
 response=await ctx.client.post(root+'/children/'+c['id']+'/actions',json=pickup(c,cid));assert response.status_code==409
