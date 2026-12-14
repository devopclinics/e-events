from unittest.mock import AsyncMock
import pytest
from sqlalchemy import select,func
from conftest import _Session
from app.models import Event,Guest
from app.routers import events

@pytest.mark.asyncio
async def test_closed_manual_invite_saves_personal_link_and_reuses_it(ctx,monkeypatch):
    ctx.login(ctx.ids['user_a'])
    mail=AsyncMock()
    monkeypatch.setattr(events,'send_manual_invite_email',mail)
    async with _Session() as db:
        event=await db.get(Event,ctx.ids['event_a']);event.invite_mode='closed';event.status='active';event.rsvp_enabled=True;event.rsvp_capacity=130
        await db.commit()
    body={'recipients':[{'name':'Invited Person','email':'invited@example.com','phone':'8325550123'}],'channels':['email']}
    url=f"/api/events/{ctx.ids['event_a']}/send-invites"
    sent=await ctx.client.post(url,json=body)
    assert sent.status_code==200,sent.text
    assert sent.json()['sent']==1
    link=mail.await_args.kwargs['invite_url']
    assert '/r/' in link and '/rsvp/' not in link
    async with _Session() as db:
        g=await db.scalar(select(Guest).where(Guest.email=='invited@example.com'))
        assert g.rsvp_status=='invited' and g.qr_generated_at is None
        assert g.phone=='+18325550123'
        token=g.invite_token
    personal=await ctx.client.get('/api/invite/token/'+token)
    assert personal.status_code==200,personal.text
    assert personal.json()['guest']['phone']=='+18325550123'
    assert personal.json()['already_responded'] is False
    again=await ctx.client.post(url,json=body)
    assert again.status_code==200
    assert mail.await_args.kwargs['invite_url']==link
    async with _Session() as db:
        assert await db.scalar(select(func.count()).where(Guest.email=='invited@example.com'))==1

@pytest.mark.asyncio
async def test_open_manual_invite_keeps_shared_link_and_no_invitee_record(ctx,monkeypatch):
    ctx.login(ctx.ids['user_a']);mail=AsyncMock();monkeypatch.setattr(events,'send_manual_invite_email',mail)
    response=await ctx.client.post(f"/api/events/{ctx.ids['event_a']}/send-invites",json={'recipients':[{'name':'Open Person','email':'open@example.com'}],'channels':['email']})
    assert response.status_code==200,response.text
    assert '/rsvp/' in mail.await_args.kwargs['invite_url']
    async with _Session() as db:
        assert await db.scalar(select(func.count()).where(Guest.email=='open@example.com'))==0
