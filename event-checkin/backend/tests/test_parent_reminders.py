import csv,io,uuid
from datetime import datetime
from unittest.mock import AsyncMock
import pytest
from sqlalchemy import select,func
from conftest import _Session
from app.models import Guest,GuestParentContact as Contact,GuestParentContactAudit,Event,User,EventUser,Membership
from app.junior_models import JuniorMessageDelivery as Delivery
from app.services import parent_reminders as service,junior_broadcasts as broadcasts

async def fixture(ctx):
    ctx.login(ctx.ids['user_a'])
    eid=ctx.ids['event_a'];url=f'/api/events/{eid}/parent-reminders'
    async with _Session() as db:
        e=await db.get(Event,eid);e.invite_mode='closed';e.is_test=True;e.setup_preferences={**(e.setup_preferences or {}),'junior_practice_source':'parent-demo'}
        gs=[Guest(event_id=eid,first_name='Amina',last_name='One',rsvp_status='invited'),Guest(event_id=eid,first_name='Bilal',last_name='Two',rsvp_status='invited'),Guest(event_id=eid,first_name='Confirmed',last_name='Three',rsvp_status='confirmed')];db.add_all(gs);await db.flush();ids=[g.id for g in gs];await db.commit()
    for gid in ids:
        r=await ctx.client.put(url+'/contacts/'+gid,json={'name':'Parent','phone':'8325550123','sms_permission':True,'invitee_permission':True});assert r.status_code==200,r.text
    return eid,url,ids

def draft():return {'body':service.DEFAULT_BODY}

@pytest.mark.asyncio
async def test_parent_contacts_dont_create_guests_and_preview_combines_only_unregistered(ctx):
    eid,url,ids=await fixture(ctx)
    async with _Session() as db:before=await db.scalar(select(func.count(Guest.id)))
    r=await ctx.client.get(url);assert r.status_code==200,r.text;assert r.json()['eligible_parent_numbers']==1 and r.json()['eligible_invitees']==2
    r=await ctx.client.post(url+'/preview',json=draft());assert r.status_code==200,r.text
    data=r.json();assert data['delivery_count']==1 and data['people_count']==1
    assert 'Amina One' in data['deliveries'][0]['body'] and 'Bilal Two' in data['deliveries'][0]['body'] and 'Confirmed Three' not in data['deliveries'][0]['body']
    assert data['deliveries'][0]['body'].startswith('Festio:') and 'STOP' in data['deliveries'][0]['body']
    async with _Session() as db:assert await db.scalar(select(func.count(Guest.id)))==before;assert not await db.scalar(select(Delivery.id))

@pytest.mark.asyncio
async def test_both_permissions_required_and_stale_contact_version(ctx):
    eid,url,ids=await fixture(ctx)
    r=await ctx.client.put(url+'/contacts/'+ids[0],json={'name':'Parent','phone':'+18325550123','sms_permission':True,'invitee_permission':False,'version':1});assert r.status_code==200
    r=await ctx.client.put(url+'/contacts/'+ids[1],json={'name':'Parent','phone':'+18325550123','sms_permission':False,'invitee_permission':True,'version':1});assert r.status_code==200
    assert (await ctx.client.get(url)).json()['eligible_parent_numbers']==0
    assert (await ctx.client.post(url+'/preview',json=draft())).status_code==400
    assert (await ctx.client.put(url+'/contacts/'+ids[0],json={'name':'Stale','version':1})).status_code==409

@pytest.mark.asyncio
async def test_fresh_review_required_no_duplicate_queued_messages(ctx):
    eid,url,ids=await fixture(ctx)
    preview=(await ctx.client.post(url+'/preview',json=draft())).json()
    async with _Session() as db:g=await db.get(Guest,ids[0]);g.rsvp_status='confirmed';await db.commit()
    data={**draft(),'confirmed':True,'acknowledge_skips':True,'preview_token':preview['preview_token'],'request_id':'parent-reminder-once'}
    assert (await ctx.client.post(url+'/send',json=data)).status_code==409
    preview=(await ctx.client.post(url+'/preview',json=draft())).json();data['preview_token']=preview['preview_token']
    a=await ctx.client.post(url+'/send',json=data);assert a.status_code==201,a.text
    b=await ctx.client.post(url+'/send',json=data);assert a.json()==b.json()
    async with _Session() as db:
        rows=(await db.scalars(select(Delivery))).all();assert len(rows)==1 and rows[0].status=='paused'
        assert 'Amina' not in rows[0].body and 'Bilal' in rows[0].body

@pytest.mark.asyncio
async def test_worker_rechecks_parent_status_and_does_not_disclose_confirmed_sibling(ctx,monkeypatch):
    eid,url,ids=await fixture(ctx)
    p=(await ctx.client.post(url+'/preview',json=draft())).json()
    r=await ctx.client.post(url+'/send',json={**draft(),'confirmed':True,'acknowledge_skips':True,'preview_token':p['preview_token'],'request_id':'parent-worker-test'});assert r.status_code==201,r.text
    identity=r.json()['delivery_ids'][0]
    async with _Session() as db:
        row=await db.get(Delivery,identity);row.status='queued'
        e=await db.get(Event,eid);e.setup_preferences={};e.is_test=False
        g=await db.get(Guest,ids[0]);g.rsvp_status='confirmed';await db.commit()
    sender=AsyncMock(return_value={'accepted':True})
    await broadcasts.deliver(identity,sessions=_Session,sender=sender)
    sender.assert_not_awaited()
    async with _Session() as db:
        row=await db.get(Delivery,identity);assert row.status=='setup_required' and 'changed' in row.error

@pytest.mark.asyncio
async def test_contact_csv_review_is_atomic_and_event_scoped(ctx):
    eid,url,ids=await fixture(ctx)
    r=await ctx.client.get(url+'/template.csv');assert r.status_code==200
    content=r.json()['csv'];assert 'guest_id' in content and 'invitee_agrees_to_parent_contact' in content
    r=await ctx.client.post(url+'/import',json={'csv_text':content});assert r.status_code==200,r.text
    token=r.json()['preview_token']
    r=await ctx.client.post(url+'/import',json={'csv_text':content,'confirmed':True,'preview_token':token});assert r.status_code==200 and not r.json()['creates_guests']
    bad=content.replace(ids[0],str(uuid.uuid4()))
    assert (await ctx.client.post(url+'/import',json={'csv_text':bad})).status_code==422
    ctx.login(ctx.ids['user_b']);assert (await ctx.client.get(url)).status_code in (403,404)

@pytest.mark.asyncio
async def test_sheet_sync_updates_contacts_without_changing_guest_or_sending(ctx):
    eid,url,ids=await fixture(ctx)
    from app.routers.guests import _process_csv
    text='first_name,last_name,email,phone,parent_name,parent_phone,parent_sms_permission,invitee_agrees_to_parent_contact\nAmina,One,,,New Parent,+18325550999,Yes,Yes\n'
    async with _Session() as db:
        result=await _process_csv(text,eid,db,source_sync=True);assert result['parent_contacts_updated']==1
        c=await db.get(Contact,ids[0]);assert c.phone=='+18325550999' and c.sms_permission and c.invitee_permission
        assert not await db.scalar(select(Delivery.id))
    async with _Session() as db:
        await _process_csv(text.replace(',Yes,Yes',',No,Yes'),eid,db,source_sync=True)
        c=await db.get(Contact,ids[0]);assert not c.sms_permission
    async with _Session() as db:
        await _process_csv('first_name,last_name\nAmina,One\n',eid,db,source_sync=True)
        c=await db.get(Contact,ids[0]);assert c.phone=='+18325550999' and not c.sms_permission

@pytest.mark.asyncio
async def test_parent_template_is_separate_and_only_sms_allowed(ctx):
    eid,url,ids=await fixture(ctx)
    assert (await ctx.client.put(url+'/template',json={'body':'Hello {{unknown}}'})).status_code==400
    assert (await ctx.client.put(url+'/template',json={'body':'Hello {{parent_name}}, please remind {{child_name}}.'})).status_code==200
    assert (await ctx.client.get(url)).json()['template'].startswith('Hello')
    assert (await ctx.client.post(url+'/preview',json={'channels':['email'],'body':'Hello'})).status_code==422
    assert (await ctx.client.get(url+'/history')).json()['items']==[]

@pytest.mark.asyncio
async def test_manual_import_stale_revision_and_blank_consent_fail_closed(ctx):
    eid,url,ids=await fixture(ctx)
    content=(await ctx.client.get(url+'/template.csv')).json()['csv']
    p=(await ctx.client.post(url+'/import',json={'csv_text':content})).json()
    r=await ctx.client.put(url+'/contacts/'+ids[0],json={'name':'Correction','phone':'+18325550123','sms_permission':True,'invitee_permission':False,'version':1});assert r.status_code==200
    assert (await ctx.client.post(url+'/import',json={'csv_text':content,'confirmed':True,'preview_token':p['preview_token']})).status_code==409
    async with _Session() as db:assert not (await db.get(Contact,ids[0])).invitee_permission

@pytest.mark.asyncio
async def test_sheet_invalid_parent_phone_revokes_permissions_and_duplicates_are_not_guessed(ctx):
    eid,url,ids=await fixture(ctx)
    from app.routers.guests import _process_csv
    text='first_name,last_name,parent_name,parent_phone,parent_sms_permission,invitee_agrees_to_parent_contact\nAmina,One,Parent,123,Yes,Yes\n'
    async with _Session() as db:
        result=await _process_csv(text,eid,db,source_sync=True);assert result['invalid_parent_phones']==1
        c=await db.get(Contact,ids[0]);assert c.phone is None and not c.sms_permission and not c.invitee_permission
        db.add(Guest(event_id=eid,first_name='Amina',last_name='One'));await db.commit()
        result=await _process_csv(text.replace(',123,',',+18325550999,'),eid,db,source_sync=True);assert result['ambiguous_parent_rows']==1
        await db.refresh(c);assert c.phone is None

@pytest.mark.asyncio
async def test_guest_view_and_messaging_view_do_not_allow_contact_mutation(ctx):
    eid,url,ids=await fixture(ctx)
    async with _Session() as db:
        u=User(name='Viewer',email='parent-viewer@example.com',role='official');db.add(u);await db.flush()
        db.add(Membership(org_id=ctx.ids['org_a'],user_id=u.id,role='staff'))
        db.add(EventUser(event_id=eid,user_id=u.id,event_role='staff',access_level='view',can_view_guests=True,can_manage_guests=False,feature_permissions={'messages':'view','guests':'view'}));await db.commit()
    ctx.login(u)
    assert (await ctx.client.get(url)).status_code==200
    assert (await ctx.client.put(url+'/contacts/'+ids[0],json={'name':'Bad'})).status_code==403
    assert (await ctx.client.post(url+'/send',json={**draft(),'request_id':'bad-viewer-send','preview_token':'0'*64,'confirmed':True})).status_code==403

@pytest.mark.asyncio
async def test_parent_history_reports_sms_attempts_and_receipts_separately(ctx):
    eid,url,ids=await fixture(ctx)
    p=(await ctx.client.post(url+'/preview',json=draft())).json()
    data={**draft(),'confirmed':True,'acknowledge_skips':True,'preview_token':p['preview_token'],'request_id':'parent-history-request'}
    r=await ctx.client.post(url+'/send',json=data);assert r.status_code==201
    history=(await ctx.client.get(url+'/history')).json();assert history['total']==1 and history['counts']=={'paused':1}
    result=(await ctx.client.get(url+'/requests/parent-history-request')).json();assert result['found'] and result['result']['operation_id']==r.json()['operation_id']
    assert not (await ctx.client.get(url+'/requests/some-other-request')).json()['found']
    report=(await ctx.client.get(url+'/report')).json();assert 'paused' in report['csv'] and 'Batch' in report['csv']

@pytest.mark.asyncio
async def test_stable_guest_id_sync_does_not_create_duplicates_when_display_name_differs(ctx):
    eid,url,ids=await fixture(ctx)
    from app.routers.guests import _process_csv
    text='guest_id,first_name,last_name,parent_name,parent_phone,parent_sms_permission,invitee_agrees_to_parent_contact\n'+ids[0]+',Different,Display,Parent,+18325550123,Yes,Yes\n'
    async with _Session() as db:
        before=await db.scalar(select(func.count(Guest.id)))
        result=await _process_csv(text,eid,db,source_sync=True);assert result['added']==0
        assert await db.scalar(select(func.count(Guest.id)))==before
        g=await db.get(Guest,ids[0]);assert g.first_name=='Amina'
        result=await _process_csv(text.replace(ids[0],str(uuid.uuid4())),eid,db,source_sync=True)
        assert result['added']==0 and result['invalid_guest_ids']==1
        assert await db.scalar(select(func.count(Guest.id)))==before

@pytest.mark.asyncio
async def test_parent_sms_worker_uses_main_messaging_without_juniors_and_tracks_receipt(ctx):
    from app.models import MessageCreditLedger
    eid,url,ids=await fixture(ctx)
    p=(await ctx.client.post(url+'/preview',json=draft())).json()
    r=await ctx.client.post(url+'/send',json={**draft(),'confirmed':True,'acknowledge_skips':True,'preview_token':p['preview_token'],'request_id':'parent-worker-positive'});assert r.status_code==201
    identity=r.json()['delivery_ids'][0]
    async with _Session() as db:
        row=await db.get(Delivery,identity);row.status='queued'
        e=await db.get(Event,eid);e.setup_preferences={};e.is_test=False;e.junior_program_enabled=False;e.is_paid=True;e.plan_tier='comp';e.message_credits=50;await db.commit()
    sender=AsyncMock(return_value={'accepted':True,'provider_id':'offline-parent-receipt','provider':'offline'})
    await broadcasts.deliver(identity,sessions=_Session,sender=sender)
    await broadcasts.deliver(identity,sessions=_Session,sender=sender);assert sender.await_count==1
    async with _Session() as db:
        row=await db.get(Delivery,identity);assert row.status=='accepted' and row.provider_id=='offline-parent-receipt'
        assert (await db.get(Guest,ids[0])).rsvp_status=='invited'
        ledger=await db.get(MessageCreditLedger,row.ledger_id);ledger.status='delivered';await db.commit()
        await broadcasts.receipts(db);await db.refresh(row);assert row.status=='delivered'
    result=(await ctx.client.get(url+'/history')).json();assert result['counts']=={'delivered':1}

@pytest.mark.asyncio
async def test_blank_templates_and_oversize_parent_messages_are_rejected(ctx):
    eid,url,ids=await fixture(ctx)
    assert (await ctx.client.put(url+'/template',json={'body':'   '})).status_code==422
    assert (await ctx.client.post(url+'/preview',json={'body':'x'*1499})).status_code==422

@pytest.mark.asyncio
async def test_regular_guest_csv_import_keeps_legacy_cross_event_copy_behavior(ctx):
    eid,url,ids=await fixture(ctx)
    from app.routers.guests import _process_csv
    async with _Session() as db:
        result=await _process_csv('guest_id,first_name,last_name\n'+str(uuid.uuid4())+',Ordinary,Import\n',eid,db)
        assert result['added']==1 and not result.get('invalid_guest_ids')

@pytest.mark.asyncio
async def test_phone_only_source_preserves_festio_permissions_until_number_changes(ctx):
    eid,url,ids=await fixture(ctx)
    from app.routers.guests import _process_csv
    text='first_name,last_name,Parent_Phone\nAmina,One,8325550123\n'
    async with _Session() as db:
        await _process_csv(text,eid,db,source_sync=True)
        c=await db.get(Contact,ids[0]);assert c.sms_permission and c.invitee_permission
        await _process_csv(text.replace('8325550123','8325550999'),eid,db,source_sync=True)
        await db.refresh(c);assert c.phone=='+18325550999' and not c.sms_permission and not c.invitee_permission
        # No source permission columns: manual approval survives the next sync.
    p=await ctx.client.post(url+'/permissions',json={'guest_ids':[ids[0]],'sms_permission':True,'invitee_permission':True});assert p.status_code==200
    r=await ctx.client.post(url+'/permissions',json={'guest_ids':[ids[0]],'sms_permission':True,'invitee_permission':True,'confirmed':True,'preview_token':p.json()['preview_token']});assert r.status_code==200
    async with _Session() as db:
        await _process_csv(text.replace('8325550123','8325550999'),eid,db,source_sync=True)
        c=await db.get(Contact,ids[0]);assert c.sms_permission and c.invitee_permission

@pytest.mark.asyncio
async def test_bulk_permissions_preview_is_required_and_stale_phone_is_not_approved(ctx):
    eid,url,ids=await fixture(ctx)
    body={'guest_ids':ids[:2],'sms_permission':False,'invitee_permission':False}
    p=(await ctx.client.post(url+'/permissions',json=body)).json()
    r=await ctx.client.post(url+'/permissions',json={**body,'confirmed':True,'preview_token':'0'*64});assert r.status_code==409
    async with _Session() as db:c=await db.get(Contact,ids[0]);c.version+=1;await db.commit()
    assert (await ctx.client.post(url+'/permissions',json={**body,'confirmed':True,'preview_token':p['preview_token']})).status_code==409
    p=(await ctx.client.post(url+'/permissions',json=body)).json()
    assert (await ctx.client.post(url+'/permissions',json={**body,'confirmed':True,'preview_token':p['preview_token']})).status_code==200
    async with _Session() as db:
        assert not (await db.get(Contact,ids[0])).sms_permission
        assert not await db.scalar(select(Delivery.id))

@pytest.mark.parametrize('value,expected',[
    ('8325550123','+18325550123'),
    ('+1 (832) 555-0123','+18325550123'),
    ('+2347040234158','+2347040234158'),
    ('8325550123,8325550999',None),
    ('+1+8325550123',None),
])
def test_parent_phone_cell_contains_one_number_only(value,expected):
    assert service.number(value)==expected

@pytest.mark.asyncio
async def test_parent_sync_uses_previously_verified_guest_identity_alias(ctx):
    eid,url,ids=await fixture(ctx)
    from app.routers.guests import _process_csv
    from app.services.guest_identity import remember_source_identity
    async with _Session() as db:
        guest=await db.get(Guest,ids[0]);guest.first_name='Previous';guest.phone='+18325550888';await remember_source_identity(db,guest);guest.first_name='Amina';await db.commit()
        result=await _process_csv('first_name,last_name,phone,Parent_Phone\nPrevious,One,+18325550888,+18325550999\n',eid,db,source_sync=True)
        assert result['added']==0 and result['parent_contacts_updated']==1
        assert (await db.get(Contact,ids[0])).phone=='+18325550999'

@pytest.mark.asyncio
async def test_default_parent_reminder_skips_all_later_batches_to_same_number(ctx):
    eid,url,ids=await fixture(ctx)
    p=(await ctx.client.post(url+'/preview',json=draft())).json()
    r=await ctx.client.post(url+'/send',json={**draft(),'confirmed':True,'acknowledge_skips':True,'preview_token':p['preview_token'],'request_id':'first-parent-dedup'});assert r.status_code==201
    # Same request remains idempotent, while a new request cannot reuse an old preview.
    r2=await ctx.client.post(url+'/send',json={**draft(),'confirmed':True,'acknowledge_skips':True,'preview_token':p['preview_token'],'request_id':'second-parent-dedup'});assert r2.status_code==409
    fresh=(await ctx.client.post(url+'/preview',json=draft())).json()
    assert fresh['delivery_count']==0 and any('already reminded' in s['reason'] for s in fresh['skipped'])
    options=(await ctx.client.get(url)).json();assert options['eligible_parent_numbers']==0 and options['previously_reminded_parent_numbers']==1
    async with _Session() as db:assert await db.scalar(select(func.count(Delivery.id)))==1

@pytest.mark.asyncio
async def test_parent_resend_requires_separate_confirmation_and_shows_previous_sms(ctx):
    eid,url,ids=await fixture(ctx)
    p=(await ctx.client.post(url+'/preview',json=draft())).json()
    first=await ctx.client.post(url+'/send',json={**draft(),'confirmed':True,'acknowledge_skips':True,'preview_token':p['preview_token'],'request_id':'resend-first-parent'});assert first.status_code==201
    async with _Session() as db:
        row=await db.get(Delivery,first.json()['delivery_ids'][0]);row.status='delivered';await db.commit()
    body={**draft(),'allow_resend':True};p=(await ctx.client.post(url+'/preview',json=body)).json()
    assert p['delivery_count']==1 and p['deliveries'][0]['previous_reminders'][0]['status']=='delivered'
    payload={**body,'confirmed':True,'acknowledge_skips':True,'preview_token':p['preview_token'],'request_id':'resend-second-parent'}
    assert (await ctx.client.post(url+'/send',json=payload)).status_code==400
    r=await ctx.client.post(url+'/send',json={**payload,'resend_confirmed':True});assert r.status_code==201,r.text

@pytest.mark.asyncio
@pytest.mark.parametrize('status',['queued','sending','accepted','review_required'])
async def test_pending_parent_sms_cannot_be_bypassed_by_resend(ctx,status):
    eid,url,ids=await fixture(ctx)
    p=(await ctx.client.post(url+'/preview',json=draft())).json()
    r=await ctx.client.post(url+'/send',json={**draft(),'confirmed':True,'acknowledge_skips':True,'preview_token':p['preview_token'],'request_id':'pending-parent-'+status});assert r.status_code==201
    async with _Session() as db:row=await db.get(Delivery,r.json()['delivery_ids'][0]);row.status=status;await db.commit()
    for allow in [False,True]:
        p=(await ctx.client.post(url+'/preview',json={**draft(),'allow_resend':allow})).json()
        assert p['delivery_count']==0 and any('pending or uncertain' in s['reason'] for s in p['skipped'])

@pytest.mark.asyncio
async def test_confirmed_failed_parent_sms_can_be_retried_without_resend_override(ctx):
    eid,url,ids=await fixture(ctx)
    p=(await ctx.client.post(url+'/preview',json=draft())).json()
    r=await ctx.client.post(url+'/send',json={**draft(),'confirmed':True,'acknowledge_skips':True,'preview_token':p['preview_token'],'request_id':'failed-parent-retry'});assert r.status_code==201
    async with _Session() as db:row=await db.get(Delivery,r.json()['delivery_ids'][0]);row.status='failed';await db.commit()
    p=(await ctx.client.post(url+'/preview',json=draft())).json();assert p['delivery_count']==1

@pytest.mark.asyncio
async def test_parent_worker_sends_only_earliest_of_two_legacy_queued_batches(ctx):
    from datetime import timedelta
    eid,url,ids=await fixture(ctx)
    p=(await ctx.client.post(url+'/preview',json=draft())).json()
    r=await ctx.client.post(url+'/send',json={**draft(),'confirmed':True,'acknowledge_skips':True,'preview_token':p['preview_token'],'request_id':'legacy-parent-first'});assert r.status_code==201
    async with _Session() as db:
        row=await db.get(Delivery,r.json()['delivery_ids'][0]);row.status='queued'
        copy=Delivery(event_id=eid,operation_id=str(uuid.uuid4()),audience='parent_reminder',channel='sms',recipient=row.recipient,recipient_name=row.recipient_name,subject=row.subject,body=row.body,context=row.context,actor_id=row.actor_id,status='queued',created_at=row.created_at+timedelta(seconds=1));db.add(copy);await db.flush();second_id=copy.id
        e=await db.get(Event,eid);e.setup_preferences={};e.is_test=False;e.junior_program_enabled=False;e.is_paid=True;e.plan_tier='comp';e.message_credits=50;await db.commit()
    sender=AsyncMock(return_value={'accepted':True,'provider_id':'offline-first-only'})
    # Deliberately process the later row first; the earlier queued row still wins.
    await broadcasts.deliver(second_id,sessions=_Session,sender=sender);assert sender.await_count==0
    await broadcasts.deliver(r.json()['delivery_ids'][0],sessions=_Session,sender=sender);assert sender.await_count==1
    await broadcasts.deliver(second_id,sessions=_Session,sender=sender);assert sender.await_count==1
    async with _Session() as db:assert (await db.get(Delivery,second_id)).status=='setup_required'

@pytest.mark.asyncio
async def test_changing_parent_sms_wording_does_not_bypass_previous_reminder(ctx):
    eid,url,ids=await fixture(ctx)
    p=(await ctx.client.post(url+'/preview',json=draft())).json()
    r=await ctx.client.post(url+'/send',json={**draft(),'confirmed':True,'acknowledge_skips':True,'preview_token':p['preview_token'],'request_id':'wording-change-parent'});assert r.status_code==201
    changed=(await ctx.client.post(url+'/preview',json={'body':'Different reminder for {{child_name}}.'})).json()
    assert changed['delivery_count']==0

@pytest.mark.asyncio
async def test_parent_samples_and_other_events_do_not_block_first_reminder(ctx):
    from app.models import EventMessageDeliveryLog
    eid,url,ids=await fixture(ctx)
    async with _Session() as db:
        foreign=Event(org_id=ctx.ids['org_b'],name='Other event',couples_name='Other',event_date=datetime.utcnow(),checkin_base_url='http://test');db.add(foreign);await db.flush()
        db.add(Delivery(event_id=foreign.id,operation_id=str(uuid.uuid4()),audience='parent_reminder',channel='sms',recipient='+18325550123',recipient_name='Other parent',subject='Other event',body='Other event message',context={},actor_id=ctx.ids['user_b'].id,status='delivered'))
        db.add(EventMessageDeliveryLog(event_id=eid,channel='sms',recipient='+18325550123',status='delivered',provider_message_id='sample-only'))
        await db.commit()
    p=(await ctx.client.post(url+'/preview',json=draft())).json()
    assert p['delivery_count']==1 and p['deliveries'][0]['previous_reminders']==[]

@pytest.mark.asyncio
async def test_parent_worker_does_not_ignore_later_created_sms_already_delivered(ctx):
    from datetime import timedelta
    eid,url,ids=await fixture(ctx)
    p=(await ctx.client.post(url+'/preview',json=draft())).json()
    r=await ctx.client.post(url+'/send',json={**draft(),'confirmed':True,'acknowledge_skips':True,'preview_token':p['preview_token'],'request_id':'older-parent-queue'});assert r.status_code==201
    async with _Session() as db:
        row=await db.get(Delivery,r.json()['delivery_ids'][0]);row.status='queued'
        db.add(Delivery(event_id=eid,operation_id=str(uuid.uuid4()),audience='parent_reminder',channel='sms',recipient=row.recipient,recipient_name=row.recipient_name,subject=row.subject,body=row.body,context=row.context,actor_id=row.actor_id,status='delivered',created_at=row.created_at+timedelta(seconds=1)))
        e=await db.get(Event,eid);e.setup_preferences={};e.is_test=False;await db.commit()
    sender=AsyncMock(return_value={'accepted':True})
    await broadcasts.deliver(r.json()['delivery_ids'][0],sessions=_Session,sender=sender)
    sender.assert_not_awaited()
