from datetime import datetime, timedelta
import pytest
from fastapi import BackgroundTasks
from sqlalchemy import select, func
from conftest import _Session
from app.models import Event, Guest, GuestProfileAudit, FestioMeOutbox
from app.routers.scanner import perform_admission
from services.attendance_links import cancellation_code, cancellation_link, valid_cancellation_code
from services.templates import build_context, render

async def seed(ctx, **changes):
    async with _Session() as db:
        event = await db.get(Event, ctx.ids['event_a'])
        event.status = 'active'
        event.event_date = datetime.utcnow() + timedelta(days=2)
        event.rsvp_enabled = True
        event.rsvp_deadline = datetime.utcnow() - timedelta(days=1)
        event.checkin_base_url = 'https://festio.events'
        event.is_paid = True
        guest = await db.scalar(select(Guest).where(Guest.event_id == event.id))
        guest.first_name, guest.last_name = 'Example', 'Participant'
        guest.phone = '+18325550100'
        guest.rsvp_status = 'confirmed'
        guest.sms_consent = True
        guest.rsvp_notes = 'Keep this note'
        for key, value in changes.items(): setattr(guest, key, value)
        await db.commit()
        return guest.id, cancellation_code(guest)

@pytest.mark.asyncio
async def test_private_lookup_confirmation_and_checkin_denial(ctx):
    gid, code = await seed(ctx)
    base = '/api/attendance/cancel/' + code
    info = await ctx.client.get(base)
    assert info.status_code == 200, info.text
    assert list(info.json()) == ['event_name']
    assert info.headers['cache-control'] == 'no-store'
    wrong = await ctx.client.post(base+'/lookup', json={'phone': '8325550199'})
    assert wrong.status_code == 404 and 'Example' not in wrong.text
    assert (await ctx.client.post(base+'/confirm', json={'phone': '8325550100'})).status_code == 422
    found = await ctx.client.post(base+'/lookup', json={'phone': '(832) 555-0100'})
    assert found.status_code == 200, found.text
    assert found.json()['guest_name'] == 'Example Participant' and found.json()['can_cancel']
    async with _Session() as db:
        assert (await db.get(Guest,gid)).rsvp_status == 'confirmed'
    result = await ctx.client.post(base+'/confirm', json={'phone': '8325550100', 'confirm': True})
    assert result.status_code == 200 and result.json()['changed'], result.text
    repeat = await ctx.client.post(base+'/confirm', json={'phone': '+1 832 555 0100', 'confirm': True})
    assert repeat.status_code == 200 and not repeat.json()['changed']
    async with _Session() as db:
        guest = await db.get(Guest,gid)
        assert guest.rsvp_status == 'declined' and guest.sms_consent and guest.rsvp_notes == 'Keep this note'
        assert await db.scalar(select(func.count()).select_from(GuestProfileAudit)) == 1
        assert await db.scalar(select(func.count()).select_from(FestioMeOutbox)) == 1
        result = await perform_admission(guest, await db.get(Event, guest.event_id), BackgroundTasks(), db)
        assert result.status == 'denied'

@pytest.mark.asyncio
@pytest.mark.parametrize('change', [{'admitted':True}, {'is_junior':True}, {'paid_ticket_order_id':'order-example'}, {'rsvp_status':'invited'}])
async def test_ineligible_cannot_cancel(ctx,change):
    gid, code = await seed(ctx, **change)
    result = await ctx.client.post('/api/attendance/cancel/'+code+'/confirm',json={'phone':'8325550100','confirm':True})
    assert result.status_code == 409, result.text
    async with _Session() as db:
        assert (await db.get(Guest,gid)).rsvp_status == change.get('rsvp_status','confirmed')
        assert await db.scalar(select(func.count()).select_from(GuestProfileAudit)) == 0

@pytest.mark.asyncio
async def test_scoped_capability_and_template(ctx):
    gid, code = await seed(ctx)
    async with _Session() as db:
        guest = await db.get(Guest,gid); event=await db.get(Event,guest.event_id)
        other=Guest(event_id=event.id,first_name='Other',last_name='Guest',phone=guest.phone,rsvp_status='confirmed')
        db.add(other);await db.flush()
        assert cancellation_code(other) != code and not valid_cancellation_code(code,other)
        assert guest.qr_token not in code
        assert render('Not coming? {{cancel_link}}',build_context(event,guest)) == 'Not coming? '+cancellation_link(event,guest)
        guest.qr_token='rotated-token';await db.commit()
    assert (await ctx.client.get('/api/attendance/cancel/'+code)).status_code == 404

@pytest.mark.asyncio
async def test_ended_event(ctx):
    gid,code=await seed(ctx)
    async with _Session() as db:
        event=await db.get(Event,ctx.ids['event_a']);event.event_end_date=datetime.utcnow()-timedelta(minutes=1);await db.commit()
    assert (await ctx.client.get('/api/attendance/cancel/'+code)).status_code == 410

@pytest.mark.asyncio
async def test_broadcast_expands_personal_link_before_delivery(ctx,monkeypatch):
    from app.routers import events
    gid,code=await seed(ctx)
    sent=[]
    async def fake_send(*args,**kwargs):sent.append(args)
    monkeypatch.setattr(events,'send_simple_email',fake_send)
    ctx.login(ctx.ids['user_a'])
    data={'subject':'Attendance reminder','message':'Not coming? {{cancel_link}}','target':'none','guest_ids':[gid],'channels':['email']}
    result=await ctx.client.post(f"/api/events/{ctx.ids['event_a']}/broadcast",json=data)
    assert result.status_code == 200, result.text
    assert len(sent)==1 and '/not-coming/'+code in sent[0][2] and '{{cancel_link}}' not in sent[0][2]
    async with _Session() as db:
        guest=await db.get(Guest,gid);guest.admitted=True;await db.commit()
    result=await ctx.client.post(f"/api/events/{ctx.ids['event_a']}/broadcast",json=data)
    assert result.status_code == 422 and len(sent)==1
