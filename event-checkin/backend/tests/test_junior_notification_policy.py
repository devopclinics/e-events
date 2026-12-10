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
