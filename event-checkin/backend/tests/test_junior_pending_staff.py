import uuid
import pytest
from sqlalchemy import select,func
from conftest import _Session
from test_junior_programme import setup
from app.models import EventUser,Guest
from app.junior_models import JuniorVolunteerMessage,JuniorVolunteerProfile

@pytest.mark.asyncio
async def test_name_only_is_visible_and_has_no_identity_or_messages_until_email_added(ctx):
 root=await setup(ctx);event=ctx.ids['event_a'];body={'request_id':str(uuid.uuid4()),'rows':[{'name':'Pending Volunteer'}]}
 async with _Session() as db:before=await db.scalar(select(func.count()).select_from(EventUser))
 r=await ctx.client.post(root+'/team/pending',json=body);assert r.status_code==201,r.text;ident=r.json()['pending_ids'][0];assert not r.json()['messages']
 assert (await ctx.client.post(root+'/team/pending',json=body)).json()==r.json()
 team=(await ctx.client.get(root+'/team')).json();p=next(p for p in team['pending_people'] if p['id']==ident);assert p['email'] is None and p['phone'] is None
 async with _Session() as db:
  assert await db.scalar(select(func.count()).select_from(EventUser))==before
  assert await db.scalar(select(func.count()).select_from(JuniorVolunteerMessage))==0
 update={'name':'Pending Volunteer','role':'volunteer','staff_type':'volunteer','version':1,'phone':'+12025550146'}
 r=await ctx.client.put(root+'/team/pending/'+ident,json=update);assert r.status_code==200 and not r.json()['activated']
 assert (await ctx.client.put(root+'/team/pending/'+ident,json=update)).status_code==409
 update.update(version=2,email='pending@example.com')
 r=await ctx.client.put(root+'/team/pending/'+ident,json=update);assert r.status_code==200,r.text;assert r.json()['activated'] and not r.json()['messages']
 team=(await ctx.client.get(root+'/team')).json();assert not team['pending_people'];assert any(p['email']=='pending@example.com' for p in team['people'])
 async with _Session() as db:
  assert await db.scalar(select(func.count()).select_from(EventUser))==before+1
  assert await db.scalar(select(func.count()).select_from(JuniorVolunteerMessage))==0

@pytest.mark.asyncio
async def test_duplicate_contact_does_not_overwrite_existing_staff_and_drafts_can_be_removed(ctx):
 root=await setup(ctx)
 r=await ctx.client.post(root+'/team/bulk',json={'request_id':str(uuid.uuid4()),'notify_email':False,'rows':[{'name':'Original Person','email':'original@example.com','role':'volunteer'}]});assert r.status_code==201,r.text
 original=r.json()['event_user_ids'][0]
 r=await ctx.client.post(root+'/team/pending',json={'request_id':str(uuid.uuid4()),'rows':[{'name':'Different Person'}]});ident=r.json()['pending_ids'][0]
 r=await ctx.client.put(root+'/team/pending/'+ident,json={'name':'Different Person','version':1,'email':'original@example.com'});assert r.status_code==409,r.text
 async with _Session() as db:assert (await db.get(JuniorVolunteerProfile,original)).name=='Original Person'
 ctx.login(ctx.ids['user_b']);assert (await ctx.client.put(root+'/team/pending/'+ident,json={'name':'Changed','version':1})).status_code in (403,404)
 ctx.login(ctx.ids['user_a']);assert (await ctx.client.request('DELETE',root+'/team/pending/'+ident,json={'version':1})).status_code==200
 assert not (await ctx.client.get(root+'/team')).json()['pending_people']


@pytest.mark.asyncio
async def test_phone_only_planning_record_requires_name_before_activation(ctx):
 root=await setup(ctx)
 r=await ctx.client.post(root+'/team/pending',json={'request_id':str(uuid.uuid4()),'rows':[{'phone':'+12025550146'}]});assert r.status_code==201,r.text
 ident=r.json()['pending_ids'][0];person=(await ctx.client.get(root+'/team')).json()['pending_people'][0];assert person['name']=='' and person['phone']=='+12025550146' and person['email'] is None
 r=await ctx.client.put(root+'/team/pending/'+ident,json={'version':1,'name':'','phone':'+12025550146','email':'phoneonly@example.com'});assert r.status_code==422
 r=await ctx.client.put(root+'/team/pending/'+ident,json={'version':1,'name':'New name','phone':'+12025550146'});assert r.status_code==200 and not r.json()['activated']
