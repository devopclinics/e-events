from datetime import datetime,timedelta
import pytest
from sqlalchemy import select,func
from conftest import _Session
from app.models import Event,Guest,InvitationRequest
from app.routers import invite

async def setup_closed(ctx):
    eid=ctx.ids['event_a']
    async with _Session() as db:
        e=await db.get(Event,eid);e.status='active';e.invite_mode='closed';e.rsvp_enabled=True
        e.rsvp_deadline=datetime.utcnow()-timedelta(seconds=1)
        e.setup_preferences={'invitation_requests':{'enabled':False}}
        token=e.rsvp_token
        db.add(Guest(event_id=eid,first_name='Waiting',last_name='Guest',invite_token='closed-unanswered',rsvp_status='invited'))
        db.add(Guest(event_id=eid,first_name='Confirmed',last_name='Guest',invite_token='closed-confirmed',rsvp_status='confirmed',qr_generated_at=datetime.utcnow()))
        await db.commit()
    return eid,token

@pytest.mark.asyncio
async def test_closed_request_page_is_clear_and_submissions_rejected(ctx):
    eid,token=await setup_closed(ctx)
    public=f'/api/invitation-requests/public/{token}'
    page=await ctx.client.get(public+'/form')
    assert page.status_code==410 and '<h1>Registration closed</h1>' in page.text
    assert '<form' not in page.text and '<input' not in page.text
    assert page.headers['cache-control']=='no-store'
    assert (await ctx.client.get(public)).status_code==410
    response=await ctx.client.post(public,json={'first_name':'New','last_name':'Guest','phone':'+18325550100','revision':'old','sms_permission':True,'adult_confirmed':True})
    assert response.status_code==410,response.text
    async with _Session() as db:assert await db.scalar(select(func.count()).select_from(InvitationRequest).where(InvitationRequest.event_id==eid))==0

@pytest.mark.asyncio
async def test_closing_registration_preserves_existing_pass_access(ctx):
    eid,token=await setup_closed(ctx)
    page=await ctx.client.get('/api/invite/token/closed-confirmed')
    assert page.status_code==200 and page.json()['guest']['rsvp_status']=='confirmed'
    denied=await ctx.client.post('/api/invite/token/closed-unanswered/rsvp',json={'status':'confirmed'})
    assert denied.status_code==410
    access=await ctx.client.post(f'/api/invite/{eid}/invitation-access',json={'contact':'+18325550100'})
    assert access.status_code==409
    async with _Session() as db:
        g=await db.scalar(select(Guest).where(Guest.invite_token=='closed-unanswered'))
        assert g.rsvp_status=='invited' and g.qr_generated_at is None

@pytest.mark.asyncio
async def test_personal_rsvp_rechecks_closure_after_event_lock(ctx,monkeypatch):
    await setup_closed(ctx)
    checks=iter([False,True])
    monkeypatch.setattr(invite,'_deadline_passed',lambda e:next(checks))
    response=await ctx.client.post('/api/invite/token/closed-unanswered/rsvp',json={'status':'confirmed'})
    assert response.status_code==410,response.text

@pytest.mark.asyncio
async def test_closed_registration_blocks_request_approvals(ctx):
    eid,token=await setup_closed(ctx)
    async with _Session() as db:
        r=InvitationRequest(event_id=eid,first_name='New',last_name='Applicant',phone='+18325550100',status='pending')
        db.add(r);await db.commit();rid=r.id
    ctx.login(ctx.ids['user_a'])
    response=await ctx.client.post(f'/api/invitation-requests/events/{eid}/review',json={'ids':[rid],'decision':'approve','confirmed':True})
    assert response.status_code==409 and 'Registration closed' in response.text
    async with _Session() as db:
        assert (await db.get(InvitationRequest,rid)).status=='pending'

def test_closed_page_escapes_event_title():
    from app.services.registration_closure import closed_registration_page
    html=closed_registration_page('<script>bad()</script>', 'safe-token')
    assert '<script>bad()</script>' not in html
    assert '&lt;script&gt;bad()&lt;/script&gt;' in html
