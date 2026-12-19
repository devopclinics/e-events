from unittest.mock import AsyncMock
import pytest
from sqlalchemy import select
from app.models import Event, Guest
from app.routers import invite
from conftest import _Session

async def prepare(ctx, monkeypatch):
    monkeypatch.setattr(invite, '_send_rsvp_invite', AsyncMock())
    async with _Session() as db:
        e = await db.get(Event, ctx.ids['event_a'])
        e.status = 'active'; e.invite_mode = 'closed'; e.rsvp_enabled = True
        e.setup_preferences = {'personal_invitation_single_use': True}
        db.add(Guest(event_id=e.id, first_name='Named', last_name='Guest', phone='+18325550100', invite_token='locked-fixture', rsvp_status='invited'))
        await db.commit()

@pytest.mark.asyncio
@pytest.mark.parametrize('change', [{'first_name':'Other'}, {'last_name':'Person'}, {'phone':'+18325550101'}, {'first_name':''}, {'phone':''}])
async def test_identity_tampering_cannot_use_invitation(ctx, monkeypatch, change):
    await prepare(ctx, monkeypatch)
    response = await ctx.client.post('/api/invite/token/locked-fixture/rsvp', json={'status':'confirmed', **change})
    assert response.status_code == 409, response.text
    async with _Session() as db:
        g = await db.scalar(select(Guest).where(Guest.invite_token=='locked-fixture'))
        assert (g.first_name,g.last_name,g.phone,g.rsvp_status,g.rsvp_responded_at)==('Named','Guest','+18325550100','invited',None)

@pytest.mark.asyncio
@pytest.mark.parametrize('status', ['confirmed','declined'])
async def test_one_response_only_with_readable_link(ctx, monkeypatch, status):
    await prepare(ctx, monkeypatch)
    meta = (await ctx.client.get('/api/invite/token/locked-fixture')).json()
    assert meta['guest']['identity_locked'] and meta['guest']['phone_locked']
    first = await ctx.client.post('/api/invite/token/locked-fixture/rsvp', json={'status':status})
    assert first.status_code == 200, first.text
    for retry in ['confirmed','declined']:
        response = await ctx.client.post('/api/invite/token/locked-fixture/rsvp', json={'status':retry})
        assert response.status_code == 409, response.text
    meta = (await ctx.client.get('/api/invite/token/locked-fixture')).json()
    assert meta['already_responded'] is True
    assert meta['guest']['rsvp_status'] == status

@pytest.mark.asyncio
async def test_matching_identity_preserves_stored_phone(ctx, monkeypatch):
    await prepare(ctx, monkeypatch)
    response=await ctx.client.post('/api/invite/token/locked-fixture/rsvp',json={'first_name':'Named','last_name':'Guest','phone':'8325550100'})
    assert response.status_code==200,response.text
    async with _Session() as db:
        g=await db.scalar(select(Guest).where(Guest.invite_token=='locked-fixture'))
        assert g.phone=='+18325550100'

@pytest.mark.asyncio
async def test_waitlisted_response_also_consumes_invitation(ctx, monkeypatch):
    await prepare(ctx, monkeypatch)
    async with _Session() as db:
        e=await db.get(Event,ctx.ids['event_a'])
        e.rsvp_capacity=0
        e.setup_preferences={**e.setup_preferences,'capacity_waitlist_enabled':True}
        await db.commit()
    first=await ctx.client.post('/api/invite/token/locked-fixture/rsvp',json={'status':'confirmed'})
    assert first.status_code==200 and first.json()['rsvp_status']=='waitlisted',first.text
    second=await ctx.client.post('/api/invite/token/locked-fixture/rsvp',json={'status':'confirmed'})
    assert second.status_code==409,second.text
    meta=(await ctx.client.get('/api/invite/token/locked-fixture')).json()
    assert meta['already_responded'] is True
