from datetime import datetime
from unittest.mock import AsyncMock
import pytest
from sqlalchemy import select,func
from conftest import _Session
from app.models import Event,Guest,ScheduledCommunication,ScheduledCommunicationDelivery,MessageTemplate
from app.routers.guests import _process_csv
from app.services.scheduled_communication_send import send_scheduled_communication

async def configure(ctx, enabled=True):
    async with _Session() as db:
        event=await db.get(Event,ctx.ids['event_a'])
        event.source_url='https://docs.google.com/spreadsheets/d/example/edit?gid=0'
        event.source_auto_invite_sms=enabled;event.source_sync_enabled=True
        event.invite_mode='closed';event.status='active';event.notify_sms=True;event.is_paid=True
        await db.commit()
    return ctx.ids['event_a']

async def rows(db):
    return list((await db.scalars(select(ScheduledCommunication))).all())

@pytest.mark.asyncio
async def test_only_future_new_source_contacts_queue_once_and_uploads_do_not(ctx):
    e=await configure(ctx,False)
    async with _Session() as db:
        await _process_csv('first_name,last_name,phone\nOld,Contact,8325550001\n',e,db,source_sync=True)
        event=await db.get(Event,e);event.source_auto_invite_sms=True;await db.commit()
        result=await _process_csv('first_name,last_name,phone\nOld,Contact,8325550001\nNew,Contact,8325550002\n',e,db,source_sync=True)
        assert result['added']==1
        queued=await rows(db);assert len(queued)==1 and queued[0].channels==['sms'] and queued[0].audience_mode=='frozen'
        target=await db.scalar(select(ScheduledCommunicationDelivery));guest=await db.get(Guest,target.guest_id);assert guest.first_name=='New'
        await _process_csv('first_name,last_name,phone\nNew,Contact,8325550002\n',e,db,source_sync=True)
        await _process_csv('first_name,last_name,phone\nUpload,Only,8325550003\n',e,db)
        await _process_csv('first_name,last_name,phone\nPreview,Only,8325550004\n',e,db,source_sync=True,dry_run=True)
        assert len(await rows(db))==1
        assert await db.scalar(select(Guest.id).where(Guest.first_name=='Preview')) is None

@pytest.mark.asyncio
async def test_existing_and_repeated_phone_numbers_are_not_auto_resent(ctx):
    e=await configure(ctx)
    async with _Session() as db:
        db.add(Guest(event_id=e,first_name='Prior',last_name='Contact',phone='(832) 555-0001'));await db.commit()
        await _process_csv('first_name,last_name,phone\nChanged,Name,8325550001\nNew,First,8325550002\nNew,Second,8325550002\n',e,db,source_sync=True)
        deliveries=list((await db.scalars(select(ScheduledCommunicationDelivery))).all())
        assert sorted(r.status for r in deliveries)==['pending','skipped','skipped']

async def setup_send(ctx,monkeypatch):
    from app import entitlements
    from app.routers import guests
    from services import messaging
    e=await configure(ctx)
    monkeypatch.setattr(messaging,'_channel_ready',lambda *a:True)
    monkeypatch.setattr(entitlements,'can_use_paid_channels',lambda *a:True)
    monkeypatch.setattr(guests,'can_use_paid_channels',lambda *a:True)
    monkeypatch.setattr(guests,'reserve_message_credit',AsyncMock(return_value=True))
    monkeypatch.setattr(guests,'last_credit_ledger_id',lambda *a:None)
    send=AsyncMock(return_value={'status':'queued','provider_message_id':'offline-id'})
    monkeypatch.setattr(messaging,'send_custom_sms',send)
    async def dispatch(ledger,fn,**kwargs):await fn(**kwargs)
    monkeypatch.setattr(guests,'send_with_credit_ledger',dispatch)
    async with _Session() as db:
        db.add(MessageTemplate(event_id=e,template_key='rsvp_invitation',sms_body='Hi {{first_name}}! Register: {{rsvp_link}}'))
        await db.commit()
        await _process_csv('first_name,last_name,phone\nNew,Contact,8325550002\n',e,db,source_sync=True)
    return e,send

@pytest.mark.asyncio
async def test_actual_dispatch_uses_saved_template_and_personal_link_sms_only_once(ctx,monkeypatch):
    e,send=await setup_send(ctx,monkeypatch)
    async with _Session() as db:
        event=await db.get(Event,e);communication=(await rows(db))[0]
        assert await send_scheduled_communication(event,communication,db)==(1,1,0)
        guest=await db.scalar(select(Guest).where(Guest.first_name=='New'))
        assert guest.invite_token and guest.invite_sent_at and guest.qr_generated_at is None
        assert send.await_count==1
        assert 'Hi New!' in send.call_args.kwargs['body']
        assert '/r/'+guest.invite_token in send.call_args.kwargs['body']
        assert await send_scheduled_communication(event,communication,db)==(1,1,0)
        assert send.await_count==1

@pytest.mark.asyncio
async def test_manual_invitation_after_sync_prevents_auto_send(ctx,monkeypatch):
    e,send=await setup_send(ctx,monkeypatch)
    async with _Session() as db:
        guest=await db.scalar(select(Guest).where(Guest.first_name=='New'));guest.invite_sent_at=datetime.utcnow();await db.commit()
        event=await db.get(Event,e);communication=(await rows(db))[0]
        assert await send_scheduled_communication(event,communication,db)==(1,0,0)
        assert (await db.scalar(select(ScheduledCommunicationDelivery))).status=='skipped'
    send.assert_not_awaited()

@pytest.mark.asyncio
async def test_in_progress_attempt_is_not_replayed_after_worker_restart(ctx,monkeypatch):
    e,send=await setup_send(ctx,monkeypatch)
    async with _Session() as db:
        row=await db.scalar(select(ScheduledCommunicationDelivery));row.status='sending';await db.commit()
        event=await db.get(Event,e);communication=(await rows(db))[0]
        assert await send_scheduled_communication(event,communication,db)==(1,0,1)
        assert row.status=='uncertain'
    send.assert_not_awaited()

@pytest.mark.asyncio
async def test_pausing_automation_prevents_claimed_job_from_sending(ctx,monkeypatch):
    from app.services import scheduled_communication_outbox as worker
    e,send=await setup_send(ctx,monkeypatch)
    async with _Session() as db:
        event=await db.get(Event,e);event.source_auto_invite_sms=False
        communication=(await rows(db))[0];communication.status='sending';cid=communication.id;await db.commit()
    await worker.process_claimed(cid)
    async with _Session() as db:assert (await db.get(ScheduledCommunication,cid)).status=='paused'
    send.assert_not_awaited()

@pytest.mark.asyncio
async def test_opted_out_new_contact_is_not_sent_an_invitation(ctx,monkeypatch):
    e,send=await setup_send(ctx,monkeypatch)
    async with _Session() as db:
        guest=await db.scalar(select(Guest).where(Guest.first_name=='New'));guest.sms_consent=False;await db.commit()
        event=await db.get(Event,e);communication=(await rows(db))[0]
        assert await send_scheduled_communication(event,communication,db)==(1,0,1)
        row=await db.scalar(select(ScheduledCommunicationDelivery));assert row.status=='failed' and 'consent' in row.error.lower()
        assert guest.invite_sent_at is None
    send.assert_not_awaited()

@pytest.mark.asyncio
async def test_turning_on_automation_does_not_queue_existing_guests(ctx,monkeypatch):
    from app.routers import events
    monkeypatch.setattr(events,'assert_feature_allowed',lambda *a:None)
    e=await configure(ctx,False)
    ctx.login(ctx.ids['superadmin'])
    response=await ctx.client.put(f'/api/events/{e}/source',json={'source_auto_invite_sms':True})
    assert response.status_code==200,response.text
    assert response.json()['source_auto_invite_sms'] is True
    async with _Session() as db:assert await rows(db)==[]

@pytest.mark.asyncio
async def test_unconnected_import_url_never_triggers_the_connected_source_automation(ctx):
    e=await configure(ctx)
    async with _Session() as db:
        await _process_csv('first_name,last_name,phone\nOther,Source,8325550007\n',e,db,source_sync='https://different.example/contacts.csv')
        assert await rows(db)==[]

@pytest.mark.asyncio
async def test_import_refreshes_source_policy_after_locking_event(ctx):
    from sqlalchemy import update
    e=await configure(ctx,False)
    async with _Session() as db:
        event=await db.get(Event,e)
        await db.execute(update(Event).where(Event.id==e).values(source_auto_invite_sms=True).execution_options(synchronize_session=False))
        await db.commit()
        assert event.source_auto_invite_sms is False
        await _process_csv('first_name,last_name,phone\nFresh,Contact,8325550008\n',e,db,source_sync=True)
        assert len(await rows(db))==1
