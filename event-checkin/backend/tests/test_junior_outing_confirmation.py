import uuid
from datetime import datetime
import pytest
from sqlalchemy import select,func,delete
from conftest import _Session
from test_junior_outing_source import prepare,apply,row
from test_junior_permissions import invite
from app.junior_models import JuniorChild,JuniorOuting,JuniorOutingMember,JuniorOutingSource,JuniorMovement,JuniorMessageDelivery,JuniorAudit
from app.services import junior_outing_source as service

async def ready(ctx,monkeypatch,status='REVIEW: Pending / Paid'):
 root,c,state,data=await prepare(ctx,monkeypatch)
 res,_=await apply(ctx,root,data);assert res.status_code==200,res.text
 oid=res.json()['outing_id']
 async with _Session() as db:
  await db.execute(delete(JuniorOutingMember).where(JuniorOutingMember.outing_id==oid));await db.commit()
 state['rows']=[row(status=status)]
 assert (await ctx.client.post(root+'/outing-source/refresh')).status_code==200
 return root,c,state,oid
async def review(ctx,root,c):
 r=await ctx.client.get(root+'/outing-source/children/'+c['id']+'/confirmation');assert r.status_code==200,r.text;return r.json()
def body(c,p,**kw):return dict(child_id=c['id'],request_id=str(uuid.uuid4()),fingerprint=p['fingerprint'],payment_confirmed=True,note='Administrator reviewed the payment receipt',**kw)

@pytest.mark.asyncio
async def test_targeted_review_authorizes_one_child_without_messages_or_custody_and_survives_refresh(ctx,monkeypatch):
 root,c,state,oid=await ready(ctx,monkeypatch);p=await review(ctx,root,c);assert p['can_confirm'] and p['sheet_unchanged']
 async with _Session() as db:
  original=await db.get(JuniorChild,c['id']);before=(original.location,original.version,original.allergy,original.accommodation)
 payload=body(c,p);response=await ctx.client.post(root+'/outing-source/confirm-child',json=payload);assert response.status_code==200,response.text
 q=response.json();assert q['qualification']['roster_authorized'] and q['sheet_unchanged'] and q['messages_sent']==q['movements_recorded']==0
 await service.refresh(ctx.ids['event_a'],'https://docs.google.com/spreadsheets/d/test123/edit?gid=23')
 async with _Session() as db:
  from app.models import Event
  ch=await db.get(JuniorChild,c['id']);assert before==(ch.location,ch.version,ch.allergy,ch.accommodation)
  source=await db.get(JuniorOutingSource,ctx.ids['event_a']);assert source.data['snapshot'][0]['payment_status']=='REVIEW: Pending / Paid'
  assert (await service.child_qualifications(await db.get(Event,ctx.ids['event_a']),db))[c['id']]['roster_authorized']
  assert await db.scalar(select(func.count(JuniorMessageDelivery.id)))==0
  assert await db.scalar(select(func.count(JuniorMovement.id)))==1
  assert await db.scalar(select(func.count(JuniorOutingMember.child_id)))==1
  audits=(await db.scalars(select(JuniorAudit).where(JuniorAudit.action=='outing_payment_confirmed'))).all();assert len(audits)==1

@pytest.mark.asyncio
async def test_retry_is_idempotent_even_if_sheet_cannot_be_fetched_and_payload_mismatch_rejected(ctx,monkeypatch):
 root,c,state,oid=await ready(ctx,monkeypatch);payload=body(c,await review(ctx,root,c))
 first=await ctx.client.post(root+'/outing-source/confirm-child',json=payload);assert first.status_code==200,first.text
 async def unavailable(url):raise RuntimeError('Must not fetch on an idempotent retry')
 monkeypatch.setattr(service,'fetch',unavailable)
 assert (await ctx.client.post(root+'/outing-source/confirm-child',json=payload)).json()==first.json()
 assert (await ctx.client.post(root+'/outing-source/confirm-child',json={**payload,'note':'Different review'})).status_code==409

@pytest.mark.asyncio
async def test_later_conflicting_sheet_status_revokes_the_review(ctx,monkeypatch):
 root,c,state,oid=await ready(ctx,monkeypatch);p=await review(ctx,root,c)
 assert (await ctx.client.post(root+'/outing-source/confirm-child',json=body(c,p))).status_code==200
 state['rows']=[row(status='Refunded')];await ctx.client.post(root+'/outing-source/refresh')
 async with _Session() as db:
  from app.models import Event
  event=await db.get(Event,ctx.ids['event_a']);q=(await service.child_qualifications(event,db))[c['id']];assert not q['paid'] and not q['roster_authorized']
  with pytest.raises(Exception):await service.require_departure(event,await db.get(JuniorChild,c['id']),await db.get(JuniorOuting,oid),await db.get(JuniorOutingMember,(oid,c['id'])),db)

@pytest.mark.asyncio
async def test_source_changed_after_preview_fails_without_recording_review(ctx,monkeypatch):
 root,c,state,oid=await ready(ctx,monkeypatch);p=await review(ctx,root,c);state['rows']=[row(status='Pending')]
 r=await ctx.client.post(root+'/outing-source/confirm-child',json=body(c,p));assert r.status_code==409,r.text
 async with _Session() as db:assert not (await db.get(JuniorOutingSource,ctx.ids['event_a'])).data.get('payment_confirmations')

@pytest.mark.asyncio
@pytest.mark.parametrize('problem',['identity','age','closed','departed','unlisted'])
async def test_review_cannot_bypass_identity_age_closed_outing_departure_or_missing_source(ctx,monkeypatch,problem):
 root,c,state,oid=await ready(ctx,monkeypatch)
 if problem in ('identity','unlisted'):
  state['rows']=[row(first='Different' if problem=='identity' else 'Amina',ref='FD-9999' if problem=='unlisted' else 'FD-1234')];await ctx.client.post(root+'/outing-source/refresh')
 else:
  async with _Session() as db:
   if problem=='age':(await db.get(JuniorChild,c['id'])).age_group='Group A'
   elif problem=='closed':(await db.get(JuniorOuting,oid)).closed=True
   else:db.add(JuniorOutingMember(outing_id=oid,child_id=c['id'],permission_verified_by=ctx.ids['user_a'].id,departed_at=datetime.utcnow()))
   await db.commit()
 p=await review(ctx,root,c);assert not p['can_confirm']
 assert (await ctx.client.post(root+'/outing-source/confirm-child',json=body(c,p))).status_code==409

@pytest.mark.asyncio
async def test_only_admins_can_review_and_confirm_and_explicit_payment_check_is_required(ctx,monkeypatch):
 root,c,state,oid=await ready(ctx,monkeypatch);p=await review(ctx,root,c);payload=body(c,p)
 assert (await ctx.client.post(root+'/outing-source/confirm-child',json={**payload,'payment_confirmed':False})).status_code==400
 assert (await ctx.client.post(root+'/outing-source/confirm-child',json={**payload,'note':' '})).status_code==400
 user,_=await invite(ctx,root,permissions=['outings','messages']);ctx.login(user)
 assert (await ctx.client.get(root+'/outing-source/children/'+c['id']+'/confirmation')).status_code==403
 assert (await ctx.client.post(root+'/outing-source/confirm-child',json=payload)).status_code==403

@pytest.mark.asyncio
async def test_other_children_memberships_remain_untouched(ctx,monkeypatch):
 root,c,state,oid=await ready(ctx,monkeypatch)
 async with _Session() as db:
  other=JuniorChild(event_id=ctx.ids['event_a'],name='Other junior',reference='FD-8888',age_group='Group D',classroom='Group A');db.add(other);await db.flush()
  db.add(JuniorOutingMember(outing_id=oid,child_id=other.id,permission_verified_by='original',source_managed=True,source_authorized=False,source_reference=other.reference));other_id=other.id;await db.commit()
 p=await review(ctx,root,c);r=await ctx.client.post(root+'/outing-source/confirm-child',json=body(c,p));assert r.status_code==200,r.text
 async with _Session() as db:
  m=await db.get(JuniorOutingMember,(oid,other_id));assert m.permission_verified_by=='original' and not m.source_authorized

@pytest.mark.asyncio
async def test_foreign_event_child_is_not_read_or_confirmed(ctx,monkeypatch):
 root,c,state,oid=await ready(ctx,monkeypatch)
 async with _Session() as db:
  from app.models import Event
  other_event=Event(org_id=ctx.ids['org_b'],name='Other event',couples_name='Test',event_date=datetime.utcnow(),checkin_base_url='http://example.test');db.add(other_event);await db.flush()
  foreign=JuniorChild(event_id=other_event.id,name='Foreign child',reference='FD-1234',age_group='Group D',classroom='Group A');db.add(foreign);await db.flush();foreign_id=foreign.id;await db.commit()
 assert (await ctx.client.get(root+'/outing-source/children/'+foreign_id+'/confirmation')).status_code==404
 p=await review(ctx,root,c)
 assert (await ctx.client.post(root+'/outing-source/confirm-child',json=body({'id':foreign_id},p))).status_code==404

@pytest.mark.asyncio
async def test_full_roster_review_honors_the_scoped_payment_review(ctx,monkeypatch):
 root,c,state,oid=await ready(ctx,monkeypatch)
 assert (await ctx.client.post(root+'/outing-source/confirm-child',json=body(c,await review(ctx,root,c)))).status_code==200
 data=(await ctx.client.get(root+'/outing-source')).json();assert data['preview']['counts']['eligible']==1
 response,_=await apply(ctx,root,data,outing_id=oid);assert response.status_code==200,response.text
 assert response.json()['authorized']==1 and response.json()['held']==0
