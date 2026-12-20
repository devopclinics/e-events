"""Staff changes retain history without creating guardian message noise."""
import pytest
from sqlalchemy import select
from conftest import _Session
from test_junior_programme import setup, child, drop, act
from app.junior_models import JuniorMovement, JuniorNotification
from app.services import junior_outbox

@pytest.mark.asyncio
async def test_staff_updates_remain_in_history_while_handoffs_notify(ctx):
    root=await setup(ctx);c=await child(ctx,root)
    assert (await ctx.client.get(root+'/notifications')).json()==[]
    c=await drop(ctx,root,c)
    before=(await ctx.client.get(root+'/notifications')).json()
    assert len(before)==2
    c=await act(ctx,root,c,'screening',allergy=False,accommodation=False)
    assert (await ctx.client.get(root+'/notifications')).json()==before
    async with _Session() as db:
        actions=(await db.scalars(select(JuniorMovement.action).where(JuniorMovement.child_id==c['id']))).all()
        assert 'intake' in actions and 'screening' in actions
    c=await act(ctx,root,c,'classroom')
    assert len((await ctx.client.get(root+'/notifications')).json())==4

@pytest.mark.asyncio
@pytest.mark.parametrize('action',['intake','correction','contact','screening','assign_wristband','clear_allergy','clear_accommodation','convention_checkin'])
async def test_legacy_staff_notice_cannot_send_or_be_requeued(ctx,action):
    root=await setup(ctx);c=await child(ctx,root);c=await drop(ctx,root,c)
    async with _Session() as db:
        move=await db.scalar(select(JuniorMovement).where(JuniorMovement.child_id==c['id'],JuniorMovement.action=='intake'));move.action=action
        original=await db.scalar(select(JuniorNotification).where(JuniorNotification.channel=='email'))
        row=JuniorNotification(event_id=ctx.ids['event_a'],movement_id=move.id,contact_id=original.contact_id,channel='email',recipient=original.recipient,body='Historical staff update',status='queued');db.add(row);await db.commit();rid=row.id
    async def forbidden(row):raise AssertionError('Staff updates must never reach a provider')
    await junior_outbox.deliver(rid,sessions=_Session,sender=forbidden)
    async with _Session() as db:
        row=await db.get(JuniorNotification,rid);assert row.status=='paused' and row.attempted_at is None
    response=await ctx.client.post(root+'/notifications/'+rid+'/retry')
    assert response.status_code==409 and 'history' in response.json()['detail']

@pytest.mark.asyncio
async def test_sms_only_policy_limits_new_notices_and_legacy_delivery(ctx):
    from app.models import Event
    root=await setup(ctx)
    async with _Session() as db:
        event=await db.get(Event,ctx.ids['event_a'])
        event.setup_preferences={**(event.setup_preferences or {}),'junior_guardian_delivery':{'actions':['dropoff','release','outing_depart','outing_return'],'channels':['sms']}}
        await db.commit()
    c=await child(ctx,root)
    c=await drop(ctx,root,c)
    notices=(await ctx.client.get(root+'/notifications')).json()
    assert len(notices)==1 and notices[0]['channel']=='sms'
    assert 'Drop-off confirmed' in notices[0]['body'] and 'Session:' not in notices[0]['body']
    c=await act(ctx,root,c,'classroom')
    assert len((await ctx.client.get(root+'/notifications')).json())==1
    async with _Session() as db:
        move=await db.scalar(select(JuniorMovement).where(JuniorMovement.child_id==c['id'],JuniorMovement.action=='classroom'))
        original=await db.get(JuniorNotification,notices[0]['id'])
        row=JuniorNotification(event_id=ctx.ids['event_a'],movement_id=move.id,contact_id=original.contact_id,channel='sms',recipient=original.recipient,body='Old classroom update',status='queued');db.add(row)
        await db.commit();rid=row.id
    async def forbidden(row):raise AssertionError('Routine updates must not send')
    await junior_outbox.deliver(rid,sessions=_Session,sender=forbidden)
    assert (await ctx.client.post(root+'/notifications/'+rid+'/retry')).status_code==409
    async with _Session() as db:
        row=await db.get(JuniorNotification,rid);assert row.status=='paused' and row.attempted_at is None


def test_custom_policy_is_bounded_and_other_events_keep_defaults():
    from types import SimpleNamespace
    from app.services.junior_notification_policy import guardian_actions,guardian_channels,GUARDIAN_HANDOFF_ACTIONS
    assert guardian_actions(SimpleNamespace(setup_preferences={}))==GUARDIAN_HANDOFF_ACTIONS
    event=SimpleNamespace(setup_preferences={'junior_guardian_delivery':{'actions':['dropoff','release','screening'],'channels':['sms','unknown']}})
    assert guardian_actions(event)=={'dropoff','release'}
    assert guardian_channels(event)==('sms',)

@pytest.mark.asyncio
async def test_admin_can_save_and_disable_channel_and_action_controls(ctx):
    root=await setup(ctx)
    r=await ctx.client.put(root+'/config',json={'enabled':True,'notifications_enabled':False,'guardian_sms_footer':False,'guardian_badges_enabled':False,'guardian_channels':['sms'],'guardian_actions':['dropoff','release','outing_depart','outing_return']})
    assert r.status_code==200,r.text
    config=(await ctx.client.get(root+'/config')).json()
    assert config['guardian_badges_enabled'] is False and config['guardian_sms_footer'] is False
    assert config['guardian_channels']==['sms'] and set(config['guardian_actions'])=={'dropoff','release','outing_depart','outing_return'}
    r=await ctx.client.put(root+'/config',json={'enabled':True,'notifications_enabled':False,'guardian_channels':[],'guardian_actions':[]})
    assert r.status_code==200,r.text
    config=(await ctx.client.get(root+'/config')).json()
    assert config['guardian_channels']==[] and config['guardian_actions']==[]
    r=await ctx.client.put(root+'/config',json={'enabled':True,'guardian_channels':['fax']})
    assert r.status_code==422

@pytest.mark.asyncio
async def test_guardian_transport_obeys_footer_switch_without_altering_body(monkeypatch):
    from types import SimpleNamespace
    from unittest.mock import AsyncMock
    from app.services.junior_notification_policy import guardian_sms_footer
    assert guardian_sms_footer(SimpleNamespace(setup_preferences={})) is True
    assert guardian_sms_footer(SimpleNamespace(setup_preferences={'junior_guardian_sms_footer':False})) is False
    sender=AsyncMock(return_value={'provider_message_id':'fixture','status':'queued'})
    monkeypatch.setattr(junior_outbox.messaging,'send_custom_sms',sender)
    row=SimpleNamespace(channel='sms',event_id='fixture',recipient='+12025550146',body='Festio: JP - Drop-off confirmed.',_sms_include_footer=False)
    assert (await junior_outbox.transport(row))['accepted']
    assert sender.call_args.kwargs['include_footer'] is False
    assert sender.call_args.kwargs['body']==row.body
