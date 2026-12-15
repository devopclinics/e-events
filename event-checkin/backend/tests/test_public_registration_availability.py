import pytest
from sqlalchemy import select
from conftest import _Session
from app.models import Event,Guest
TOKEN='b30f3bf2-593c-4ea0-8d7f-39cdff5042d8'

async def setup(ctx,publish=True):
    async with _Session() as db:
        event=await db.get(Event,ctx.ids['event_a']);event.status='active';event.rsvp_enabled=True;event.invite_mode='closed'
        event.rsvp_token=TOKEN;event.rsvp_capacity=130
        event.setup_preferences={'public_registration_availability':publish}
        db.add_all([Guest(event_id=event.id,first_name=status,last_name='Person',rsvp_status=status) for status in ['confirmed','confirmed','invited','pending','declined','waitlisted']])
        await db.commit()

@pytest.mark.asyncio
async def test_public_count_uses_only_confirmed_and_refreshes_after_cancellation(ctx):
    await setup(ctx)
    url=f'/api/invite/link/{TOKEN}/availability'
    response=await ctx.client.get(url)
    assert response.status_code==200,response.text
    assert response.json()=={'capacity':130,'confirmed':2,'remaining':128,'registration_open':True}
    assert 'no-store' in response.headers['cache-control']
    async with _Session() as db:
        guest=await db.scalar(select(Guest).where(Guest.event_id==ctx.ids['event_a'],Guest.rsvp_status=='confirmed'));guest.rsvp_status='declined';await db.commit()
    assert (await ctx.client.get(url)).json()['remaining']==129
    # Publishing totals never bypasses invitation-only registration.
    denied=await ctx.client.post(f"/api/invite/{ctx.ids['event_a']}/rsvp",json={'first_name':'Not','last_name':'Invited','email':'not@example.com'})
    assert denied.status_code==403

@pytest.mark.asyncio
async def test_other_events_do_not_publish_counts_without_opt_in(ctx):
    await setup(ctx,False)
    assert (await ctx.client.get(f'/api/invite/link/{TOKEN}/availability')).status_code==404
    assert (await ctx.client.get('/api/invite/link/unknown/availability')).status_code==404

@pytest.mark.asyncio
async def test_full_and_closed_registration_does_not_advertise_available_places(ctx):
    await setup(ctx)
    async with _Session() as db:
        event=await db.get(Event,ctx.ids['event_a']);event.rsvp_capacity=1;event.rsvp_enabled=False;await db.commit()
    data=(await ctx.client.get(f'/api/invite/link/{TOKEN}/availability')).json()
    assert data['remaining']==0 and data['registration_open'] is False
    assert set(data)=={'capacity','confirmed','remaining','registration_open'}
