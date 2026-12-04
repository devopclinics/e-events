import uuid
import pytest
from sqlalchemy import select,func
from conftest import _Session
from app.models import Guest
from app.junior_models import JuniorChild,JuniorContact,JuniorMovement,JuniorAudit
from test_junior_programme import setup,child,drop
from test_junior_permissions import invite

def collector(**changes):return {'name':'Khadijah Bello','phone':'+12025550147','relationship':'Aunt','adult_verified':True,'authorization_confirmed':True,**changes}
def pickup(c,**changes):return {'request_id':str(uuid.uuid4()),'version':c['version'],'action':'release','identity_checked':True,'new_collector':collector(),**changes}

@pytest.mark.asyncio
async def test_new_collector_and_release_atomic_idempotent_with_phone(ctx):
 root=await setup(ctx);c=await drop(ctx,root,await child(ctx,root));body=pickup(c);path=root+'/children/'+c['id']+'/actions'
 r=await ctx.client.post(path,json=body);assert r.status_code==200,r.text;assert r.json()['location']=='released'
 async with _Session() as db:
  contact=await db.scalar(select(JuniorContact).where(JuniorContact.child_id==c['id'],JuniorContact.name=='Khadijah Bello'));assert contact.phone==body['new_collector']['phone'] and contact.relationship=='Aunt' and contact.adult_verified and contact.pickup_authorized and not contact.notify and not contact.sms_consent
  guest=await db.get(Guest,contact.guardian_guest_id);assert not guest.admitted and not guest.whatsapp_consent
  m=await db.scalar(select(JuniorMovement).where(JuniorMovement.request_id==body['request_id']));assert m.contact_id==contact.id and m.phone==contact.phone and m.relationship=='Aunt' and m.adult_name==contact.name
  assert await db.scalar(select(JuniorAudit.id).where(JuniorAudit.action=='collector_authorized_at_pickup'))
 assert (await ctx.client.post(path,json=body)).status_code==200
 assert (await ctx.client.post(path,json={**body,'new_collector':collector(name='Different person')})).status_code==409
 async with _Session() as db:assert await db.scalar(select(func.count()).select_from(JuniorContact).where(JuniorContact.child_id==c['id']))==2

@pytest.mark.asyncio
@pytest.mark.parametrize('patch',[{'identity_checked':False},{'new_collector':collector(adult_verified=False)},{'new_collector':collector(authorization_confirmed=False)}])
async def test_requires_adulthood_authorization_identity_without_partial_save(ctx,patch):
 root=await setup(ctx);c=await drop(ctx,root,await child(ctx,root));r=await ctx.client.post(root+'/children/'+c['id']+'/actions',json=pickup(c,**patch));assert r.status_code==400,r.text
 async with _Session() as db:
  assert (await db.get(JuniorChild,c['id'])).location=='reception'
  assert not await db.scalar(select(JuniorContact.id).where(JuniorContact.name=='Khadijah Bello'))
  assert not await db.scalar(select(Guest.id).where(Guest.first_name=='Khadijah'))

@pytest.mark.asyncio
async def test_requires_guardian_edit_permission_preserves_existing_pickup(ctx):
 root=await setup(ctx);c=await drop(ctx,root,await child(ctx,root));user,_=await invite(ctx,root,permissions=['checkin']);ctx.login(user);path=root+'/children/'+c['id']+'/actions'
 assert (await ctx.client.post(path,json=pickup(c))).status_code==403
 detail=(await ctx.client.get(root+'/children/'+c['id'])).json();existing=detail['contacts'][0]
 r=await ctx.client.post(path,json=pickup(c,new_collector=None,contact_id=existing['id']));assert r.status_code==200,r.text

@pytest.mark.asyncio
async def test_rejects_stale_invalid_and_mixed_details(ctx):
 root=await setup(ctx);c=await drop(ctx,root,await child(ctx,root));path=root+'/children/'+c['id']+'/actions'
 for body,status in [(pickup(c,version=c['version']-1),409),(pickup(c,new_collector=collector(phone='123')),422),(pickup(c,contact_id='another'),400),(pickup(c,new_collector=collector(relationship='  ')),422)]:
  r=await ctx.client.post(path,json=body);assert r.status_code==status,r.text
 async with _Session() as db:assert not await db.scalar(select(JuniorContact.id).where(JuniorContact.name=='Khadijah Bello'))

@pytest.mark.asyncio
async def test_custom_collector_relationship_is_preserved_on_later_linked_dropoff(ctx):
 root=await setup(ctx);c=await drop(ctx,root,await child(ctx,root));r=await ctx.client.post(root+'/children/'+c['id']+'/actions',json=pickup(c));assert r.status_code==200,r.text;c=r.json()
 detail=(await ctx.client.get(root+'/children/'+c['id'])).json();contact=next(p for p in detail['contacts'] if p['name']=='Khadijah Bello')
 r=await ctx.client.post(root+'/children/'+c['id']+'/actions',json={'request_id':str(uuid.uuid4()),'version':c['version'],'action':'dropoff','contact_id':contact['id'],'identity_checked':True,'allergy':False,'accommodation':False,'screening_wristband_assigned':True});assert r.status_code==200,r.text
 async with _Session() as db:
  move=await db.scalar(select(JuniorMovement).where(JuniorMovement.child_id==c['id'],JuniorMovement.action=='dropoff').order_by(JuniorMovement.occurred_at.desc()));assert move.relationship=='Aunt' and move.phone==contact['phone']
