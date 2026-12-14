from unittest.mock import AsyncMock
import pytest
from sqlalchemy import select, func
from conftest import _Session
from app import database
from app.config import settings
from services import email_service
from app.models import Event, Guest
from app.routers import invite, guests

@pytest.mark.asyncio
@pytest.mark.parametrize('contact,channel', [(' INVITED@EXAMPLE.COM ', 'email'), ('(832) 555-0123', 'sms')])
async def test_saved_contact_only_delivery_no_credentials_or_registration(ctx, monkeypatch, contact, channel):
    monkeypatch.setattr(database, 'AsyncSessionLocal', _Session)
    monkeypatch.setattr(invite, 'allow_recovery', AsyncMock(return_value=True))
    send = AsyncMock(return_value=True)
    monkeypatch.setattr(email_service, 'send_simple_email', send)
    monkeypatch.setattr(invite, 'send_with_credit_ledger', send)
    monkeypatch.setattr(invite, 'reserve_message_credit', AsyncMock(return_value=True))
    monkeypatch.setattr(invite, 'can_use_paid_channels', lambda event: True)
    monkeypatch.setattr(invite, 'last_credit_ledger_id', lambda event: 'test-ledger')
    monkeypatch.setattr(settings, 'public_base_url', 'https://festio.example.org')
    event_id = ctx.ids['event_a']
    async with _Session() as db:
        event = await db.get(Event, event_id)
        event.status='active'; event.invite_mode='closed'; event.rsvp_enabled=True
        guest=Guest(event_id=event_id, first_name='Private', last_name='Invitee', email='invited@example.com', phone='+18325550123', invite_token='secret-not-public', rsvp_status='invited')
        db.add(guest); await db.commit()
        count = await db.scalar(select(func.count()).select_from(Guest))
    result=await ctx.client.post(f'/api/invite/{event_id}/invitation-access',json={'contact':contact})
    assert result.status_code==202, result.text
    assert result.headers['cache-control']=='no-store'
    assert 'secret-not-public' not in result.text and 'Private' not in result.text
    assert send.await_count==1
    args,kwargs=send.await_args
    if channel == 'email':
        assert kwargs['to_email']=='invited@example.com'
        assert '/r/secret-not-public' in kwargs['html_body']
    else:
        assert kwargs['phone']=='+18325550123'
        assert '/r/secret-not-public' in kwargs['body']
    async with _Session() as db:
        assert await db.scalar(select(func.count()).select_from(Guest))==count
        row=await db.scalar(select(Guest).where(Guest.invite_token=='secret-not-public'))
        assert row.rsvp_status=='invited' and row.qr_generated_at is None
    send.reset_mock()
    missing=await ctx.client.post(f'/api/invite/{event_id}/invitation-access',json={'contact':'missing@example.com'})
    assert missing.json()==result.json()
    send.assert_not_awaited()
    invalid=await ctx.client.post(f'/api/invite/{event_id}/invitation-access',json={'contact':'not-a-phone'})
    assert invalid.status_code==422

@pytest.mark.asyncio
async def test_cooldown_skips_delivery(ctx,monkeypatch):
    gate=AsyncMock(return_value=False)
    monkeypatch.setattr(invite,'allow_recovery',gate)
    send=AsyncMock()
    monkeypatch.setattr(invite,'_resend_matched_invitation',send)
    async with _Session() as db:
        event=await db.get(Event,ctx.ids['event_a']);event.status='active';event.invite_mode='closed';event.rsvp_enabled=True
        await db.commit()
    result=await ctx.client.post(f"/api/invite/{ctx.ids['event_a']}/invitation-access",json={'contact':'invited@example.com'})
    assert result.status_code==202
    send.assert_not_awaited()

@pytest.mark.asyncio
async def test_contact_in_other_event_never_receives_link(ctx, monkeypatch):
    from datetime import datetime
    monkeypatch.setattr(database, 'AsyncSessionLocal', _Session)
    monkeypatch.setattr(invite, 'allow_recovery', AsyncMock(return_value=True))
    sender=AsyncMock()
    monkeypatch.setattr(email_service, 'send_simple_email', sender)
    async with _Session() as db:
        event=await db.get(Event,ctx.ids['event_a']);event.status='active';event.invite_mode='closed';event.rsvp_enabled=True
        other=Event(org_id=ctx.ids['org_b'],name='Another event',couples_name='Other',event_date=datetime(2027,1,2),checkin_base_url='https://festio.example.org')
        db.add(other);await db.flush()
        db.add(Guest(event_id=other.id,first_name='Elsewhere',last_name='Only',email='outside@example.com',rsvp_status='invited'))
        await db.commit()
    result=await ctx.client.post(f"/api/invite/{ctx.ids['event_a']}/invitation-access",json={'contact':'outside@example.com'})
    assert result.status_code==202
    sender.assert_not_awaited()
