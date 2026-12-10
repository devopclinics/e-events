"""The common feature switch must preserve Juniors setup and event boundaries."""
import pytest
from conftest import _Session
from app.models import Event
from app.junior_models import JuniorConfig

@pytest.mark.asyncio
async def test_feature_switch_preserves_configuration_and_other_events(ctx):
    ctx.login(ctx.ids['user_a'])
    event_id = ctx.ids['event_a']
    async with _Session() as db:
        other = Event(org_id=ctx.ids['org_b'], name='Other event', couples_name='Other', event_date=__import__('datetime').datetime(2026,12,1), checkin_base_url='http://test')
        db.add(other)
        await db.flush()
        other_id = other.id
        db.add(JuniorConfig(event_id=event_id, classrooms=['Room A'], notifications_enabled=False))
        await db.commit()
    for enabled in (True, False, True):
        response = await ctx.client.patch(f'/api/events/{event_id}/features', json={'junior_program_enabled': enabled})
        assert response.status_code == 200, response.text
        assert response.json()['junior_program_enabled'] is enabled
        async with _Session() as db:
            config = await db.get(JuniorConfig, event_id)
            assert config.classrooms == ['Room A']
            assert config.notifications_enabled is False
            assert (await db.get(Event, other_id)).junior_program_enabled is False
    response = await ctx.client.get(f'/api/events/{event_id}/junior/config')
    assert response.status_code == 200, response.text
    assert response.json()['enabled'] is True

@pytest.mark.asyncio
async def test_feature_switch_requires_event_admin_and_real_boolean(ctx):
    ctx.login(ctx.ids['user_b'])
    url = f"/api/events/{ctx.ids['event_a']}/features"
    response = await ctx.client.patch(url, json={'junior_program_enabled': True})
    assert response.status_code in (403, 404), response.text
    ctx.login(ctx.ids['user_a'])
    response = await ctx.client.patch(url, json={'junior_program_enabled': 'false'})
    assert response.status_code == 422, response.text
    async with _Session() as db:
        assert (await db.get(Event, ctx.ids['event_a'])).junior_program_enabled is False
