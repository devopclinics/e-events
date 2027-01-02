import pytest
from sqlalchemy import select,func
from conftest import _Session,app,get_current_user
from app.models import Event,Guest,SeatingTable,User,Membership,EventUser,GuestProfileAudit

async def seed(ctx):
 async with _Session() as db:
  event=await db.get(Event,ctx.ids['event_a'])
  table=SeatingTable(event_id=event.id,name='M01',capacity=8);db.add(table);await db.flush()
  guest=await db.scalar(select(Guest).where(Guest.event_id==event.id));guest.rsvp_status='confirmed';guest.table_id=table.id;guest.seat_number='1';guest.phone='+18325550100';guest.rsvp_notes='PRIVATE NOTES';guest.gender='Male'
  db.add_all([Guest(event_id=event.id,first_name='Unassigned',last_name='Confirmed',rsvp_status='confirmed'),Guest(event_id=event.id,first_name='Declined',last_name='Guest',rsvp_status='declined',table_id=table.id),Guest(event_id=event.id,first_name='Test',last_name='Guest',rsvp_status='confirmed',table_id=table.id,is_test=True)])
  other=Event(org_id=ctx.ids['org_b'],name='Other event',couples_name='Other',event_date=event.event_date,checkin_base_url='http://x');db.add(other);await db.flush();db.add(SeatingTable(event_id=other.id,name='FOREIGN-TABLE',capacity=8));db.add(Guest(event_id=other.id,first_name='Foreign',last_name='Person',rsvp_status='confirmed'))
  staff=User(name='Print staff',email='printer@example.test',role='official');db.add(staff);await db.flush();db.add(Membership(org_id=ctx.ids['org_a'],user_id=staff.id,role='staff'))
  access=EventUser(event_id=event.id,user_id=staff.id,event_role='staff',access_level='view',can_view_guests=True,feature_permissions={'guests':'view','export':'none'});db.add(access);await db.commit();return event.id,guest.id,table.id,staff,access.id

@pytest.mark.asyncio
async def test_print_roster_minimal_confirmed_scoped_and_read_only(ctx):
 eid,gid,tid,staff,access=await seed(ctx);ctx.login(ctx.ids['user_a'])
 async with _Session() as db:
  guest=await db.get(Guest,gid);before={c.name:getattr(guest,c.name) for c in Guest.__table__.columns};audits=await db.scalar(select(func.count()).select_from(GuestProfileAudit))
 result=await ctx.client.get(f'/api/events/{eid}/guests/export/name-tags');assert result.status_code==200,result.text
 data=result.json();assert data['event']['id']==eid and len(data['guests'])==2 and len(data['tables'])==1
 assert {g['rsvp_status'] for g in data['guests']}=={'confirmed'} and {t['name'] for t in data['tables']}=={'M01'}
 assert set(data['event'])=={'id','name','event_date','timezone'}
 assert all(set(g)=={'id','event_id','first_name','last_name','rsvp_status','table_id','seat_number'} for g in data['guests'])
 assert not any(value in result.text for value in ['PRIVATE NOTES','FOREIGN-TABLE','Foreign','printer@example.test','18325550100','qr_token','invite_token','rsvp_notes','gender'])
 assert result.headers['cache-control']=='no-store' and result.headers['referrer-policy']=='no-referrer'
 assert (await ctx.client.post(f'/api/events/{eid}/guests/export/name-tags',json={})).status_code==405
 async with _Session() as db:
  guest=await db.get(Guest,gid);assert before=={c.name:getattr(guest,c.name) for c in Guest.__table__.columns}
  assert audits==await db.scalar(select(func.count()).select_from(GuestProfileAudit))

@pytest.mark.asyncio
async def test_guest_view_does_not_grant_print_export_access(ctx):
 eid,gid,tid,staff,aid=await seed(ctx);ctx.login(staff)
 assert (await ctx.client.get(f'/api/events/{eid}/guests/export/name-tags')).status_code==403
 async with _Session() as db:
  access=await db.get(EventUser,aid);access.feature_permissions={'guests':'view','export':'view'};await db.commit()
 assert (await ctx.client.get(f'/api/events/{eid}/guests/export/name-tags')).status_code==200
 async with _Session() as db:
  access=await db.get(EventUser,aid);access.guest_service_scoped=True;await db.commit()
 assert (await ctx.client.get(f'/api/events/{eid}/guests/export/name-tags')).status_code==403
 ctx.login(ctx.ids['user_b']);assert (await ctx.client.get(f'/api/events/{eid}/guests/export/name-tags')).status_code==404

@pytest.mark.asyncio
async def test_print_roster_requires_authentication(ctx):
 original=app.dependency_overrides.pop(get_current_user)
 try:
  result=await ctx.client.get(f"/api/events/{ctx.ids['event_a']}/guests/export/name-tags")
  assert result.status_code==401,result.text
 finally:app.dependency_overrides[get_current_user]=original
