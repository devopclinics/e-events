import uuid
from datetime import datetime
from unittest.mock import AsyncMock
import pytest
from sqlalchemy import select,func
from conftest import _Session
from app.models import Event,Guest,InvitationRequest as Application,ScheduledCommunication as Communication,ScheduledCommunicationDelivery as Delivery
from app.services import scheduled_communication_send as sender

async def setup(ctx):
    ctx.login(ctx.ids['user_a']);eid=ctx.ids['event_a'];url='/api/invitation-requests/events/'+eid
    async with _Session() as db:
        e=await db.get(Event,eid);e.rsvp_enabled=True;e.invite_mode='closed';e.status='active';token=e.rsvp_token or str(uuid.uuid4());e.rsvp_token=token;await db.commit()
    opts=(await ctx.client.get(url)).json()
    configuration={**opts['configuration'],'enabled':True,'revision':opts['revision'],'questions':[{'id':'marital','label':'Marital status','type':'select','required':True,'options':['Never married','Divorced','Widowed','Currently married','Prefer not to say']}]}
    r=await ctx.client.put(url+'/configuration',json=configuration);assert r.status_code==200,r.text
    public='/api/invitation-requests/public/'+token
    c=(await ctx.client.get(public)).json()
    return eid,url,public,c['revision']
def body(revision,phone='+18325550123'):
    return {'first_name':'Amina','last_name':'Example','phone':phone,'revision':revision,'answers':{'marital':'Never married'},'sms_permission':True,'adult_confirmed':True}

@pytest.mark.asyncio
async def test_request_is_separate_private_and_deduplicated(ctx):
    eid,url,public,revision=await setup(ctx)
    async with _Session() as db:before=await db.scalar(select(func.count()).select_from(Guest))
    assert (await ctx.client.post(public,json=body(revision))).status_code==200
    assert (await ctx.client.post(public,json=body(revision,'(832) 555-0123'))).json()['received'] is True
    async with _Session() as db:
        assert await db.scalar(select(func.count()).select_from(Guest))==before
        assert await db.scalar(select(func.count()).select_from(Application))==1
        assert not await db.scalar(select(Communication.id))
    assert (await ctx.client.get(public+'/form')).status_code==200
    assert 'answers' not in (await ctx.client.get(public)).json()
    ctx.login(ctx.ids['user_b']);assert (await ctx.client.get(url)).status_code in (403,404)

@pytest.mark.asyncio
@pytest.mark.parametrize('field,value',[('sms_permission',False),('adult_confirmed',False),('answers',{'marital':'Unknown'}),('answers',{}),('answers',{'extra':'x'}),('phone','123'),('first_name',' ')])
async def test_validation(ctx,field,value):
    eid,url,public,revision=await setup(ctx);data=body(revision);data[field]=value
    assert (await ctx.client.post(public,json=data)).status_code==422

@pytest.mark.asyncio
async def test_question_snapshots_stale_revision_and_disable(ctx):
    eid,url,public,revision=await setup(ctx);await ctx.client.post(public,json=body(revision))
    opts=(await ctx.client.get(url)).json();c={**opts['configuration'],'revision':opts['revision'],'questions':[]}
    assert (await ctx.client.put(url+'/configuration',json=c)).status_code==200
    assert (await ctx.client.post(public,json=body(revision,'8325550124'))).status_code==409
    assert (await ctx.client.put(url+'/configuration',json=c)).status_code==409
    opts=(await ctx.client.get(url)).json();assert opts['requests'][0]['questions'][0]['label']=='Marital status'
    assert (await ctx.client.put(url+'/configuration',json={**opts['configuration'],'revision':opts['revision'],'enabled':False})).status_code==200
    assert (await ctx.client.get(public)).status_code==404

@pytest.mark.asyncio
async def test_approval_once_no_rsvp_and_decline_no_guest(ctx):
    eid,url,public,revision=await setup(ctx);await ctx.client.post(public,json=body(revision))
    req=(await ctx.client.get(url)).json()['requests'][0];decision={'ids':[req['id']],'decision':'approve','confirmed':True}
    assert (await ctx.client.post(url+'/review',json={**decision,'confirmed':False})).status_code==400
    assert (await ctx.client.post(url+'/review',json=decision)).status_code==200
    assert (await ctx.client.post(url+'/review',json=decision)).status_code==200
    async with _Session() as db:
        r=await db.get(Application,req['id']);g=await db.get(Guest,r.guest_id)
        assert g.rsvp_status=='invited' and not g.rsvp_responded_at and not g.qr_generated_at
        assert r.reviewed_by==ctx.ids['user_a'].id
        com=await db.get(Communication,r.communication_id);assert com.approved_request_invitation and com.channels==['sms']
        assert await db.scalar(select(func.count()).select_from(Delivery))==1
    await ctx.client.post(public,json=body(revision,'8325550124'));req=(await ctx.client.get(url)).json()['requests'][0]
    assert (await ctx.client.post(url+'/review',json={'ids':[req['id']],'decision':'decline','confirmed':True})).status_code==200
    async with _Session() as db:r=await db.get(Application,req['id']);assert r.status=='declined' and not r.guest_id

@pytest.mark.asyncio
async def test_existing_invitation_and_foreign_event_protected(ctx):
    eid,url,public,revision=await setup(ctx)
    async with _Session() as db:db.add(Guest(event_id=eid,first_name='Amina',last_name='Example',phone='+18325550123',invite_sent_at=datetime.utcnow(),rsvp_status='confirmed'));await db.commit()
    await ctx.client.post(public,json=body(revision));req=(await ctx.client.get(url)).json()['requests'][0]
    async with _Session() as db:
        foreign=Event(org_id=ctx.ids['org_b'],name='Other',couples_name='Other',event_date=datetime.utcnow(),checkin_base_url='http://test');db.add(foreign);await db.commit();foreign_id=foreign.id
    assert (await ctx.client.post('/api/invitation-requests/events/'+foreign_id+'/review',json={'ids':[req['id']],'decision':'approve','confirmed':True})).status_code in (403,404)
    assert (await ctx.client.post(url+'/review',json={'ids':[req['id']],'decision':'approve','confirmed':True})).status_code==200
    async with _Session() as db:assert not await db.scalar(select(Communication.id))

@pytest.mark.asyncio
async def test_worker_checks_prior_invitation_and_never_replays_uncertain(ctx,monkeypatch):
    eid,url,public,revision=await setup(ctx);await ctx.client.post(public,json=body(revision));req=(await ctx.client.get(url)).json()['requests'][0]
    await ctx.client.post(url+'/review',json={'ids':[req['id']],'decision':'approve','confirmed':True})
    transport=AsyncMock(return_value=['sms']);monkeypatch.setattr(sender,'_send_invitation',transport)
    async with _Session() as db:
        r=await db.get(Application,req['id']);g=await db.get(Guest,r.guest_id);g.invite_sent_at=datetime.utcnow();await db.commit()
        e=await db.get(Event,eid);com=await db.get(Communication,r.communication_id);await sender.send_scheduled_communication(e,com,db)
        d=await db.scalar(select(Delivery));assert d.status=='skipped'
        d.status='sending';g.invite_sent_at=None;await db.commit();await sender.send_scheduled_communication(e,com,db);assert d.status=='uncertain'
    transport.assert_not_awaited()


@pytest.mark.asyncio
async def test_approved_worker_runs_without_source_sync(ctx,monkeypatch):
    eid,url,public,revision=await setup(ctx);await ctx.client.post(public,json=body(revision));req=(await ctx.client.get(url)).json()['requests'][0]
    await ctx.client.post(url+'/review',json={'ids':[req['id']],'decision':'approve','confirmed':True})
    transport=AsyncMock(return_value=['sms']);monkeypatch.setattr(sender,'_send_invitation',transport)
    async with _Session() as db:
        r=await db.get(Application,req['id']);e=await db.get(Event,eid);e.source_sync_enabled=False;e.source_auto_invite_sms=False;e.source_url=None;await db.commit()
        com=await db.get(Communication,r.communication_id);result=await sender.send_scheduled_communication(e,com,db);assert result==(1,1,0)
        assert (await db.scalar(select(Delivery))).status=='sent'
    transport.assert_awaited_once()

@pytest.mark.asyncio
async def test_configuration_refreshes_locked_event_before_revision_check(ctx):
    from sqlalchemy import update
    from fastapi import HTTPException
    from app.routers import invitation_requests as router
    eid,url,public,rev=await setup(ctx)
    async with _Session() as db:
        e=await db.get(Event,eid);old=router.config(e);fresh={**old,'title':'Changed by another reviewer'}
        await db.execute(update(Event).where(Event.id==eid).values(setup_preferences={**(e.setup_preferences or {}),'invitation_requests':fresh}).execution_options(synchronize_session=False))
        with pytest.raises(HTTPException) as exc:
            await router.configure(eid,router.Configuration(**old,revision=rev),db,ctx.ids['user_a'])
        assert exc.value.status_code==409

@pytest.mark.asyncio
async def test_waitlist_only_reopens_requests_without_registration_or_messages(ctx):
    from datetime import timedelta
    eid,url,public,_=await setup(ctx)
    async with _Session() as db:
        e=await db.get(Event,eid);e.rsvp_deadline=datetime.utcnow()-timedelta(days=1);e.rsvp_capacity=100;await db.commit()
        before=await db.scalar(select(func.count()).select_from(Guest))
    opts=(await ctx.client.get(url)).json()
    c={**opts['configuration'],'waitlist_only':True,'revision':opts['revision'],'title':'Join the waiting list','introduction':'Registration is closed. Request a place for review; no place is guaranteed.'}
    assert (await ctx.client.put(url+'/configuration',json=c)).status_code==200
    p=await ctx.client.get(public);assert p.status_code==200,p.text
    assert p.json()['intake_mode']=='waiting_list' and p.json()['configuration']['title']=='Join the waiting list'
    assert (await ctx.client.get(public+'/form')).status_code==200
    assert (await ctx.client.post(public,json=body(p.json()['revision']))).json()['intake_mode']=='waiting_list'
    assert (await ctx.client.post(public,json=body(p.json()['revision']))).status_code==200
    async with _Session() as db:
        requests=(await db.scalars(select(Application))).all();assert len(requests)==1 and requests[0].status=='pending' and requests[0].intake_mode=='waiting_list' and requests[0].guest_id is None
        assert await db.scalar(select(func.count()).select_from(Guest))==before
        assert not await db.scalar(select(Communication.id))
        e=await db.get(Event,eid);assert e.rsvp_deadline<datetime.utcnow()
    assert (await ctx.client.post(url+'/review',json={'ids':[requests[0].id],'decision':'approve','confirmed':True})).status_code==409
    opts=(await ctx.client.get(url)).json()
    assert (await ctx.client.put(url+'/configuration',json={**opts['configuration'],'waitlist_only':False,'revision':opts['revision']})).status_code==200
    assert (await ctx.client.get(public)).status_code==410
    assert (await ctx.client.get(public+'/form')).status_code==410
    assert (await ctx.client.post(public,json=body(p.json()['revision'],'8325550199'))).status_code==410

@pytest.mark.asyncio
async def test_waitlist_only_does_not_requeue_an_already_confirmed_guest(ctx):
    from datetime import timedelta
    eid,url,public,_=await setup(ctx)
    async with _Session() as db:
        e=await db.get(Event,eid);e.rsvp_deadline=datetime.utcnow()-timedelta(days=1)
        db.add(Guest(event_id=eid,first_name='Amina',last_name='Example',phone='+18325550123',rsvp_status='confirmed'));await db.commit()
    opts=(await ctx.client.get(url)).json()
    assert (await ctx.client.put(url+'/configuration',json={**opts['configuration'],'waitlist_only':True,'revision':opts['revision']})).status_code==200
    p=(await ctx.client.get(public)).json()
    assert (await ctx.client.post(public,json=body(p['revision']))).json()=={'received':True,'intake_mode':'waiting_list'}
    async with _Session() as db:
        assert not await db.scalar(select(Application.id)) and not await db.scalar(select(Communication.id))
        assert (await db.scalar(select(Guest).where(Guest.phone=='+18325550123'))).rsvp_status=='confirmed'
