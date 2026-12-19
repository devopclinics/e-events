import json,uuid
from unittest.mock import AsyncMock
from sqlalchemy import select,func
import pytest
from conftest import _Session
from test_junior_programme import setup
from test_junior_team import add,person
from test_junior_schedule import row
from app.junior_models import JuniorVolunteerMessage as Message,JuniorVolunteerShift as Shift
from app.services import junior_team as team

async def prepared(ctx):
 root=await setup(ctx);people,_=await add(ctx,root,[person('one@example.com',name='First Staff'),person('two@example.com',name='Second Staff'),person('none@example.com',name='No shifts')],notify_email=False)
 rows=[row('one@example.com',task='First only'),row('two@example.com',row_id='second',task='Second only')]
 preview=(await ctx.client.post(root+'/team/schedule/preview',json={'rows':rows})).json()
 applied=await ctx.client.post(root+'/team/schedule/apply',json={'rows':rows,'fingerprint':preview['fingerprint']});assert applied.status_code==200,applied.text
 return root,people
@pytest.mark.asyncio
async def test_schedule_preview_and_queue_are_private_live_only_and_idempotent(ctx):
 root,people=await prepared(ctx)
 p=(await ctx.client.post(root+'/team/schedule/email/preview',json={})).json();assert len(p['recipients'])==2 and p['shift_count']==2
 assert all(len(x['shifts'])==1 for x in p['recipients'])
 request={'request_id':str(uuid.uuid4()),'fingerprint':p['fingerprint']}
 first=await ctx.client.post(root+'/team/schedule/email/send',json=request);assert first.status_code==200,first.text
 repeat=await ctx.client.post(root+'/team/schedule/email/send',json=request);assert first.json()==repeat.json()
 async with _Session() as db:
  messages=(await db.scalars(select(Message))).all();assert len(messages)==2
  for msg in messages:
   data=json.loads(msg.body);assert data['email']==msg.recipient and len(data['shifts'])==1
   event=await db.get(__import__('app.models',fromlist=['Event']).Event,ctx.ids['event_a']);html=team.email_html(msg,event)
   assert ('First only' in html)==(msg.recipient=='one@example.com')
   assert ('Second only' in html)==(msg.recipient=='two@example.com')
 status=await ctx.client.get(root+'/team/schedule/email/status',params={'request_id':request['request_id']});assert status.status_code==200
 assert all(m['status']=='queued' for m in status.json()['messages'])
@pytest.mark.asyncio
async def test_stale_preview_foreign_selection_and_nonmember_are_rejected(ctx):
 root,_=await prepared(ctx);p=(await ctx.client.post(root+'/team/schedule/email/preview',json={})).json()
 async with _Session() as db:
  shift=await db.scalar(select(Shift));shift.version+=1;await db.commit()
 assert (await ctx.client.post(root+'/team/schedule/email/send',json={'request_id':str(uuid.uuid4()),'fingerprint':p['fingerprint']})).status_code==409
 assert (await ctx.client.post(root+'/team/schedule/email/preview',json={'event_user_ids':['foreign']})).status_code==404
 ctx.login(ctx.ids['user_b']);assert (await ctx.client.post(root+'/team/schedule/email/preview',json={})).status_code in (403,404)
@pytest.mark.asyncio
async def test_one_person_scope_and_changed_schedule_cancel_before_delivery(ctx):
 root,_=await prepared(ctx);all_people=(await ctx.client.post(root+'/team/schedule/email/preview',json={})).json();eid=all_people['recipients'][0]['event_user_id']
 p=(await ctx.client.post(root+'/team/schedule/email/preview',json={'event_user_ids':[eid]})).json();assert len(p['recipients'])==1
 queued=(await ctx.client.post(root+'/team/schedule/email/send',json={'request_id':str(uuid.uuid4()),'fingerprint':p['fingerprint'],'event_user_ids':[eid]})).json()
 async with _Session() as db:
  shift=await db.scalar(select(Shift).where(Shift.event_user_id==eid));shift.version+=1;await db.commit()
 sender=AsyncMock(return_value=True);await team.deliver(queued['messages'][0]['id'],sessions=_Session,sender=sender);sender.assert_not_awaited()
 async with _Session() as db:assert (await db.get(Message,queued['messages'][0]['id'])).status=='cancelled'

@pytest.mark.asyncio
async def test_unchanged_reviewed_schedule_is_delivered_by_existing_worker(ctx):
 root,_=await prepared(ctx);p=(await ctx.client.post(root+'/team/schedule/email/preview',json={})).json()
 queued=(await ctx.client.post(root+'/team/schedule/email/send',json={'request_id':str(uuid.uuid4()),'fingerprint':p['fingerprint']})).json()
 sender=AsyncMock(return_value=True)
 await team.deliver(queued['messages'][0]['id'],sessions=_Session,sender=sender)
 sender.assert_awaited_once()
 async with _Session() as db:assert (await db.get(Message,queued['messages'][0]['id'])).status=='accepted'
