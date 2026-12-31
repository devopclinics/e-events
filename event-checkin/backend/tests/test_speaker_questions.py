import uuid
import pytest
from sqlalchemy import select
from conftest import _Session
from app.models import Event, Guest, GuestSpeaker, SpeakerQuestion
async def setup(ctx):
 ctx.login(ctx.ids['user_a'])
 async with _Session() as db:
  e=await db.get(Event,ctx.ids['event_a']);e.speaker_enabled=True;e.is_paid=True
  g=await db.scalar(select(Guest).where(Guest.event_id==e.id));g.qr_token='question-guest';g.rsvp_status='confirmed'
  s=GuestSpeaker(event_id=e.id,name='Test speaker',is_active=True);db.add(s)
  other=Event(org_id=ctx.ids['org_b'],name='Other',couples_name='Other',event_date=e.event_date,checkin_base_url='http://x');db.add(other);await db.commit();ctx.ids['event_b']=other.id;return s.id

def payload(**kw):return dict(token='question-guest',request_id=str(uuid.uuid4()),body='How can we prepare?',**kw)
def submit(ctx):return f"/api/speakers/{ctx.ids['event_a']}/questions"
def inbox(ctx):return f"/api/events/{ctx.ids['event_a']}/speakers/questions"
@pytest.mark.asyncio
async def test_anonymous_private_storage_retry_and_tenant_isolation(ctx):
 speaker=await setup(ctx);data=payload(speaker_id=speaker,anonymous=True)
 r=await ctx.client.post(submit(ctx),json=data);assert r.status_code==201,r.text
 qid=r.json()['id'];assert (await ctx.client.post(submit(ctx),json=data)).json()['id']==qid
 async with _Session() as db:
  row=await db.get(SpeakerQuestion,qid);assert row.guest_id is None and row.submitted_name is None
 r=await ctx.client.get(inbox(ctx));assert r.status_code==200,r.text
 assert r.json()['total']==1
 q=r.json()['items'][0];assert q['anonymous'] and q['submitted_name'] is None and 'guest_id' not in q
 assert q['speaker_name']=='Test speaker'
 assert (await ctx.client.patch(inbox(ctx)+'/'+qid,json={'status':'reviewed'})).json()['status']=='reviewed'
 assert (await ctx.client.get(inbox(ctx)+'?status=new')).json()['total']==0
 assert (await ctx.client.get(inbox(ctx)+'?status=reviewed&speaker_id='+speaker+'&search=prepare')).json()['total']==1
 assert (await ctx.client.post(submit(ctx),json={**data,'body':'Changed'})).status_code==409
 ctx.login(ctx.ids['user_b'])
 assert (await ctx.client.get(inbox(ctx))).status_code==404
 assert (await ctx.client.patch(inbox(ctx)+'/'+qid,json={'status':'answered'})).status_code==404
@pytest.mark.asyncio
async def test_named_registration_name_and_no_contact_details(ctx):
 await setup(ctx);r=await ctx.client.post(submit(ctx),json=payload(anonymous=False));assert r.status_code==201,r.text
 q=(await ctx.client.get(inbox(ctx))).json()['items'][0];assert q['submitted_name']=='G One' and not q['anonymous']
 assert 'email' not in q and 'phone' not in q
 async with _Session() as db:assert (await db.get(SpeakerQuestion,r.json()['id'])).guest_id
@pytest.mark.asyncio
async def test_invalid_access_and_validation(ctx):
 await setup(ctx)
 assert (await ctx.client.post(submit(ctx),json={**payload(),'token':'invalid'})).status_code==404
 assert (await ctx.client.post(submit(ctx),json=payload(speaker_id='unknown'))).status_code==404
 for body in ['  ','x'*3001]:assert (await ctx.client.post(submit(ctx),json={**payload(),'body':body})).status_code==422
 assert (await ctx.client.post(f"/api/speakers/{ctx.ids['event_b']}/questions",json=payload())).status_code in (400,404)
 async with _Session() as db:
  g=await db.scalar(select(Guest).where(Guest.qr_token=='question-guest'));g.rsvp_status='invited';await db.commit()
 assert (await ctx.client.post(submit(ctx),json=payload())).status_code==403
@pytest.mark.asyncio
async def test_per_guest_rate_limit_retry_and_pagination(ctx):
 await setup(ctx);first=payload();assert (await ctx.client.post(submit(ctx),json=first)).status_code==201
 for _ in range(19):assert (await ctx.client.post(submit(ctx),json=payload())).status_code==201
 assert (await ctx.client.post(submit(ctx),json=payload())).status_code==429
 assert (await ctx.client.post(submit(ctx),json=first)).status_code==201
 assert (await ctx.client.get(inbox(ctx)+'?limit=5&offset=5')).json()['total']==20

@pytest.mark.asyncio
async def test_anonymous_only_event_does_not_retain_guest_identity(ctx):
 await setup(ctx)
 async with _Session() as db:
  e=await db.get(Event,ctx.ids['event_a']);e.setup_preferences={'speaker_questions_anonymous_only':True};await db.commit()
 r=await ctx.client.post(submit(ctx),json=payload(anonymous=False));assert r.status_code==201,r.text
 async with _Session() as db:
  row=await db.get(SpeakerQuestion,r.json()['id']);assert row.anonymous and row.guest_id is None and row.submitted_name is None
