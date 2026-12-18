import uuid
from datetime import datetime,timedelta
import pytest
from sqlalchemy import select,func
from conftest import _Session
from test_invitation_requests import setup,body
from app.models import InvitationReviewLink as Link,InvitationReviewSession as Session,InvitationReviewAudit as Audit,InvitationRequest as Application,Guest,ScheduledCommunication as Communication,ScheduledCommunicationDelivery as Delivery,Event,User,Membership
from app import ratelimit
H={'X-Festio-Review':'1','Origin':'http://test'}
@pytest.fixture(autouse=True)
def fresh_limits():ratelimit._local.clear()
async def prepare(ctx):
 eid,url,public,rev=await setup(ctx)
 r=await ctx.client.put(url+'/review-link',json={'enabled':True});assert r.status_code==200,r.text
 d=r.json();assert len(d['pin'])==6 and d['url'].startswith('/api/invitation-requests/review/')
 return eid,url,public,rev,d
async def unlock(ctx,d,**kw):
 return await ctx.client.post(d['url']+'/unlock',json={'pin':d['pin'],'reviewer_name':'Planner Example',**kw},headers=H)
async def submit(ctx,public,rev):
 r=await ctx.client.post(public,json=body(rev));assert r.status_code==200,r.text
 async with _Session() as db:return (await db.scalar(select(Application))).id

@pytest.mark.asyncio
async def test_anonymous_pin_wall_and_minimal_listing_no_tokens(ctx):
 eid,url,public,rev,d=await prepare(ctx);rid=await submit(ctx,public,rev)
 r=await ctx.client.get(d['url']);assert r.status_code==200 and 'Planner Example' not in r.text and 'Amina' not in r.text
 assert "frame-ancestors 'none'" in r.headers['content-security-policy'] and r.headers['cache-control']=='no-store'
 assert (await ctx.client.get(d['url']+'/requests')).status_code==401
 r=await unlock(ctx,d);assert r.status_code==200,r.text;assert 'HttpOnly' in r.headers['set-cookie'] and 'SameSite=strict' in r.headers['set-cookie']
 r=await ctx.client.get(d['url']+'/requests');assert r.status_code==200,r.text;data=r.json();assert data['requests'][0]['id']==rid and data['reviewer_name']=='Planner Example'
 assert not {'guest_id','communication_id','invite_token','qr_token','public_url','configuration'}&set(data['requests'][0])
 assert r.headers['cache-control']=='no-store'
 async with _Session() as db:
  session=await db.scalar(select(Session));secret=ctx.client.cookies.get('festio_invitation_review');assert session.token_hash!=secret

@pytest.mark.asyncio
async def test_shared_approval_reuses_existing_queue_idempotently_and_audits(ctx):
 eid,url,public,rev,d=await prepare(ctx);rid=await submit(ctx,public,rev);assert (await unlock(ctx,d)).status_code==200
 payload={'ids':[rid],'decision':'approve','confirmed':True}
 assert (await ctx.client.post(d['url']+'/decision',json=payload,headers=H)).status_code==200
 assert (await ctx.client.post(d['url']+'/decision',json=payload,headers=H)).status_code==200
 async with _Session() as db:
  r=await db.get(Application,rid);guest=await db.get(Guest,r.guest_id);assert r.status=='approved' and guest.rsvp_status=='invited' and not guest.admitted
  assert await db.scalar(select(func.count(Communication.id)).where(Communication.approved_request_invitation.is_(True)))==1
  assert await db.scalar(select(func.count(Delivery.id)))==1
  a=await db.scalar(select(Audit).where(Audit.decision=='approve'));assert a.reviewer_name=='Planner Example' and a.request_ids==[rid]

@pytest.mark.asyncio
async def test_decline_sends_nothing_and_unconfirmed_action_rejected(ctx):
 eid,url,public,rev,d=await prepare(ctx);rid=await submit(ctx,public,rev);await unlock(ctx,d)
 payload={'ids':[rid],'decision':'decline'}
 assert (await ctx.client.post(d['url']+'/decision',json=payload,headers=H)).status_code==400
 payload['confirmed']=True;assert (await ctx.client.post(d['url']+'/decision',json=payload,headers=H)).status_code==200
 async with _Session() as db:
  assert (await db.get(Application,rid)).status=='declined'
  assert await db.scalar(select(func.count(Delivery.id)))==0

@pytest.mark.asyncio
async def test_wrong_pin_lockout_is_durable_and_reset_revokes_sessions(ctx):
 eid,url,public,rev,d=await prepare(ctx)
 for _ in range(10):assert (await unlock(ctx,d,pin='000000' if d['pin']!='000000' else '111111')).status_code==403
 # DB lockout remains even after clearing process-local limits.
 ratelimit._local.clear();assert (await unlock(ctx,d)).status_code==429
 reset=(await ctx.client.put(url+'/review-link',json={'enabled':True,'reset_pin':True})).json();assert (await unlock(ctx,reset)).status_code==200
 await ctx.client.put(url+'/review-link',json={'enabled':True,'reset_pin':True})
 assert (await ctx.client.get(d['url']+'/requests')).status_code==401

@pytest.mark.asyncio
async def test_disable_expiry_logout_and_cross_event_session_are_enforced(ctx):
 eid,url,public,rev,d=await prepare(ctx);await unlock(ctx,d)
 assert (await ctx.client.post(d['url']+'/logout',headers=H)).status_code==200
 assert (await ctx.client.get(d['url']+'/requests')).status_code==401
 await unlock(ctx,d)
 async with _Session() as db:
  s=await db.scalar(select(Session).where(Session.token_hash.is_not(None)));s.expires_at=datetime.utcnow()-timedelta(seconds=1);await db.commit()
 assert (await ctx.client.get(d['url']+'/requests')).status_code==401
 await unlock(ctx,d)
 async with _Session() as db:
  row=await db.get(Link,eid);e=Event(org_id=ctx.ids['org_a'],name='Other event',couples_name='Other',event_date=datetime.utcnow(),checkin_base_url='http://test',status='active',rsvp_enabled=True,invite_mode='closed');db.add(e);await db.flush();copy=Link(event_id=e.id,token='other-'+uuid.uuid4().hex,pin_hash=row.pin_hash,created_by=row.created_by,expires_at=row.expires_at);db.add(copy);await db.commit();other=copy.token
 # A valid session cannot unlock another event, even with the same authorizer.
 assert (await ctx.client.get('/api/invitation-requests/review/'+other+'/requests')).status_code==401
 await ctx.client.put(url+'/review-link',json={'enabled':False});assert (await ctx.client.get(d['url']+'/requests')).status_code==404
 reset=(await ctx.client.put(url+'/review-link',json={'enabled':True})).json();assert (await ctx.client.get(d['url']+'/requests')).status_code==401
 async with _Session() as db:row=await db.get(Link,eid);row.expires_at=datetime.utcnow()-timedelta(seconds=1);await db.commit()
 assert (await ctx.client.post(d['url']+'/unlock',json={'pin':d['pin'],'reviewer_name':'Planner'},headers=H)).status_code==404

@pytest.mark.asyncio
async def test_creator_revocation_csrf_and_mixed_event_ids_fail_closed(ctx):
 eid,url,public,rev,d=await prepare(ctx);rid=await submit(ctx,public,rev)
 assert (await ctx.client.post(d['url']+'/unlock',json={'pin':d['pin'],'reviewer_name':'Planner'},headers={'X-Festio-Review':'1','Origin':'https://evil.example'})).status_code==403
 assert (await ctx.client.post(d['url']+'/unlock',json={'pin':d['pin'],'reviewer_name':'Planner'})).status_code==403
 await unlock(ctx,d)
 payload={'ids':[rid,str(uuid.uuid4())],'decision':'approve','confirmed':True};assert (await ctx.client.post(d['url']+'/decision',json=payload,headers=H)).status_code==404
 async with _Session() as db:
  assert (await db.get(Application,rid)).status=='pending';row=await db.get(Link,eid);user=await db.get(User,row.created_by);user.is_active=False;await db.commit()
 assert (await ctx.client.get(d['url']+'/requests')).status_code==403

@pytest.mark.asyncio
async def test_waitlist_context_and_admin_controls_are_scoped(ctx):
 eid,url,public,rev,d=await prepare(ctx);await unlock(ctx,d)
 async with _Session() as db:e=await db.get(Event,eid);e.rsvp_capacity=1;e.setup_preferences={**(e.setup_preferences or {}),'capacity_waitlist_enabled':True};db.add(Guest(event_id=eid,first_name='Full',last_name='Capacity',rsvp_status='confirmed'));await db.commit()
 data=(await ctx.client.get(d['url']+'/requests')).json();assert data['capacity_waitlist_active'] is True and data['capacity']==1
 opts=(await ctx.client.get(url+'/review-link')).json();assert 'pin' not in opts and 'pin_hash' not in opts and len(opts['history'])==1
 ctx.login(ctx.ids['user_b']);assert (await ctx.client.put(url+'/review-link',json={'enabled':False})).status_code in (403,404)
