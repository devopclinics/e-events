import pytest
from sqlalchemy import select
from app.models import Event, Guest
from app.routers import invite
from conftest import _Session

@pytest.mark.asyncio
async def test_closed_invites_count_confirmations_not_invitation_audience(ctx, monkeypatch):
    async def no_send(*args, **kwargs):
        return None
    monkeypatch.setattr(invite, '_send_rsvp_invite', no_send)
    event_id = ctx.ids['event_a']
    async with _Session() as db:
        event = await db.get(Event, event_id)
        event.status = 'active'
        event.invite_mode = 'closed'
        event.rsvp_enabled = True
        event.rsvp_capacity = 1
        db.add_all([Guest(event_id=event_id, first_name='Invited', last_name=str(i),
                          invite_token=f'personal-{i}', rsvp_status='invited') for i in range(3)])
        await db.commit()
    denied = await ctx.client.post(f'/api/invite/{event_id}/rsvp', json={
        'first_name': 'Uninvited', 'last_name': 'Person', 'email': 'uninvited@example.com'})
    assert denied.status_code == 403
    first = await ctx.client.post('/api/invite/token/personal-0/rsvp', json={'status': 'confirmed'})
    assert first.status_code == 200, first.text
    retry = await ctx.client.post('/api/invite/token/personal-0/rsvp', json={'status': 'confirmed'})
    assert retry.status_code == 200, retry.text
    full = await ctx.client.post('/api/invite/token/personal-1/rsvp', json={'status': 'confirmed'})
    assert full.status_code == 409, full.text
    async with _Session() as db:
        unchanged = await db.scalar(select(Guest).where(Guest.invite_token == 'personal-1'))
        assert unchanged.rsvp_status == 'invited'
        assert unchanged.qr_generated_at is None
    decline = await ctx.client.post('/api/invite/token/personal-0/rsvp', json={'status': 'declined'})
    assert decline.status_code == 200, decline.text
    freed = await ctx.client.post('/api/invite/token/personal-1/rsvp', json={'status': 'confirmed'})
    assert freed.status_code == 200, freed.text
