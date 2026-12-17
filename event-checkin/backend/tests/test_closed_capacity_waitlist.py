from datetime import datetime,timedelta
from unittest.mock import AsyncMock
import pytest
from sqlalchemy import select,func
from conftest import _Session
from app.models import Event,Guest,InvitationRequest
from app.routers import invite,guests

async def setup(ctx,monkeypatch,count=130):
    ctx.login(ctx.ids['user_a']);eid=ctx.ids['event_a']
    monkeypatch.setattr(invite,'_send_rsvp_invite',AsyncMock())
    monkeypatch.setattr(guests,'_dispatch_invite',AsyncMock(return_value=True))
    async with _Session() as db:
        e=await db.get(Event,eid);e.status='active';e.invite_mode='closed';e.rsvp_enabled=True;e.rsvp_capacity=130;e.notify_rsvp_responses=False;e.setup_preferences={'capacity_waitlist_enabled':True,'public_registration_availability':True}
        db.add_all([Guest(event_id=eid,first_name='Confirmed',last_name=str(i),rsvp_status='confirmed',invite_token=f'confirmed-{i}') for i in range(count)])
        db.add_all([Guest(event_id=eid,first_name='Invited',last_name=str(i),rsvp_status='invited',invite_token=f'waiting-{i}') for i in range(3)])
        await db.commit();token=e.rsvp_token
    return eid,token

@pytest.mark.asyncio
async def test_130_confirmed_personal_links_join_waitlist_without_ticket(ctx,monkeypatch):
    eid,token=await setup(ctx,monkeypatch)
    meta=(await ctx.client.get('/api/invite/token/waiting-0')).json()
    assert meta['event']['rsvp_count']==130 and meta['event']['rsvp_waitlist_enabled'] is True
    first=await ctx.client.post('/api/invite/token/waiting-0/rsvp',json={'status':'confirmed'})
    assert first.status_code==200 and first.json()['rsvp_status']=='waitlisted' and not first.json()['qr_token'],first.text
    async with _Session() as db:
        g=await db.scalar(select(Guest).where(Guest.invite_token=='waiting-0'));stamp=g.waitlisted_at;assert stamp and not g.qr_generated_at
        assert await db.scalar(select(func.count()).select_from(Guest).where(Guest.event_id==eid,Guest.rsvp_status=='confirmed'))==130
    repeat=await ctx.client.post('/api/invite/token/waiting-0/rsvp',json={'status':'confirmed'});assert repeat.json()['rsvp_status']=='waitlisted'
    async with _Session() as db:g=await db.scalar(select(Guest).where(Guest.invite_token=='waiting-0'));assert g.waitlisted_at==stamp
    invite._send_rsvp_invite.assert_not_awaited()
    denied=await ctx.client.post(f'/api/invite/{eid}/rsvp',json={'first_name':'Uninvited','last_name':'Person','email':'uninvited@example.com'});assert denied.status_code==403

@pytest.mark.asyncio
async def test_last_place_confirms_then_next_waitlists(ctx,monkeypatch):
    eid,token=await setup(ctx,monkeypatch,129)
    first=await ctx.client.post('/api/invite/token/waiting-0/rsvp',json={'status':'confirmed'});assert first.json()['rsvp_status']=='confirmed'
    second=await ctx.client.post('/api/invite/token/waiting-1/rsvp',json={'status':'confirmed'});assert second.json()['rsvp_status']=='waitlisted'
    availability=(await ctx.client.get(f'/api/invite/link/{token}/availability')).json();assert availability['confirmed']==130 and availability['remaining']==0 and availability['waitlist_enabled'] is True

@pytest.mark.asyncio
async def test_declining_unconfirmed_person_cannot_overbook_and_manual_promotion_blocks(ctx,monkeypatch):
    eid,token=await setup(ctx,monkeypatch)
    await ctx.client.post('/api/invite/token/waiting-0/rsvp',json={'status':'confirmed'})
    await ctx.client.post('/api/invite/token/waiting-1/rsvp',json={'status':'declined'})
    async with _Session() as db:g=await db.scalar(select(Guest).where(Guest.invite_token=='waiting-0'));assert g.rsvp_status=='waitlisted';gid=g.id
    response=await ctx.client.post(f'/api/events/{eid}/guests/{gid}/promote');assert response.status_code==409
    guests._dispatch_invite.assert_not_awaited()

@pytest.mark.asyncio
async def test_confirmed_cancellation_promotes_first_waitlisted_only(ctx,monkeypatch):
    eid,token=await setup(ctx,monkeypatch)
    await ctx.client.post('/api/invite/token/waiting-0/rsvp',json={'status':'confirmed'})
    await ctx.client.post('/api/invite/token/waiting-1/rsvp',json={'status':'confirmed'})
    response=await ctx.client.post('/api/invite/token/confirmed-0/rsvp',json={'status':'declined'});assert response.status_code==200
    async with _Session() as db:
        first=await db.scalar(select(Guest).where(Guest.invite_token=='waiting-0'));second=await db.scalar(select(Guest).where(Guest.invite_token=='waiting-1'))
        assert first.rsvp_status=='confirmed' and first.waitlisted_at is None and first.qr_generated_at
        assert second.rsvp_status=='waitlisted'
        assert await db.scalar(select(func.count()).select_from(Guest).where(Guest.event_id==eid,Guest.rsvp_status=='confirmed'))==130

@pytest.mark.asyncio
async def test_existing_confirmed_rsvp_keeps_place_at_capacity(ctx,monkeypatch):
    eid,token=await setup(ctx,monkeypatch)
    response=await ctx.client.post('/api/invite/token/confirmed-0/rsvp',json={'status':'confirmed'});assert response.json()['rsvp_status']=='confirmed'

@pytest.mark.asyncio
async def test_public_waiting_request_is_tagged_and_requires_approval(ctx,monkeypatch):
    from app.routers.invitation_requests import Configuration,revision,config
    eid,token=await setup(ctx,monkeypatch);url='/api/invitation-requests/events/'+eid
    opts=(await ctx.client.get(url)).json()
    configuration={**opts['configuration'],'revision':opts['revision'],'enabled':True,'questions':[]}
    assert (await ctx.client.put(url+'/configuration',json=configuration)).status_code==200
    public='/api/invitation-requests/public/'+token
    page=(await ctx.client.get(public)).json();assert page['intake_mode']=='waiting_list' and page['configuration']['title']=='Join the waiting list'
    submitted=await ctx.client.post(public,json={'first_name':'Waiting','last_name':'Applicant','phone':'8325550123','revision':page['revision'],'answers':{},'adult_confirmed':True,'sms_permission':True});assert submitted.status_code==200 and submitted.json()['intake_mode']=='waiting_list'
    async with _Session() as db:
        r=await db.scalar(select(InvitationRequest).where(InvitationRequest.event_id==eid));assert r.status=='pending' and r.intake_mode=='waiting_list' and not r.guest_id and not r.communication_id
    listed=(await ctx.client.get(url)).json();assert listed['requests'][0]['intake_mode']=='waiting_list'


@pytest.mark.asyncio
async def test_waitlisted_person_has_no_valid_ticket_and_cannot_be_admitted(ctx,monkeypatch):
    from fastapi import BackgroundTasks
    from app.routers.scanner import perform_admission
    eid,token=await setup(ctx,monkeypatch)
    await ctx.client.post('/api/invite/token/waiting-0/rsvp',json={'status':'confirmed'})
    async with _Session() as db:
        g=await db.scalar(select(Guest).where(Guest.invite_token=='waiting-0'));e=await db.get(Event,eid);qr=g.qr_token
        result=await perform_admission(g,e,BackgroundTasks(),db);assert result.status=='denied' and not g.admitted
    response=await ctx.client.get('/api/scan/'+qr+'/ticket');assert response.status_code==200 and response.json()['status']=='invalid'
