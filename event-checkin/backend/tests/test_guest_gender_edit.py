import csv,io
import pytest
from sqlalchemy import select
from conftest import _Session
from app.models import Guest,GuestProfileAudit,RSVPQuestion,RSVPAnswer

@pytest.mark.asyncio
async def test_organizer_gender_edit_clear_and_reporting_preserve_registration(ctx):
    eid=ctx.ids['event_a']
    async with _Session() as db:
        g=await db.scalar(select(Guest).where(Guest.event_id==eid))
        gid=g.id;g.gender='Male';g.rsvp_status='confirmed'
        before=(g.first_name,g.last_name,g.phone,g.qr_token,g.rsvp_status)
        q=RSVPQuestion(event_id=eid,question='Gender',question_type='select');db.add(q);await db.flush()
        db.add(RSVPAnswer(guest_id=gid,question_id=q.id,answer='Female'));await db.commit()
    ctx.login(ctx.ids['user_a'])
    url=f'/api/events/{eid}/guests/{gid}'
    assert next(g for g in (await ctx.client.get(f'/api/events/{eid}/guests')).json() if g['id']==gid)['gender']=='Female'
    # Explicit organizer correction wins even when matching the imported value.
    response=await ctx.client.patch(url,json={'gender':'Male'})
    assert response.status_code==200 and response.json()['gender']=='Male',response.text
    stats=(await ctx.client.get(f'/api/events/{eid}/dashboard/demographics')).json()
    assert stats['confirmed']['male']==1 and stats['confirmed']['female']==0
    rows=list(csv.reader(io.StringIO((await ctx.client.get(f'/api/events/{eid}/guests/export?fmt=csv&sections=guests')).text)))
    assert rows[1][rows[0].index('Gender')]=='Male'
    assert (await ctx.client.patch(url,json={'gender':''})).status_code==200
    listed=(await ctx.client.get(f'/api/events/{eid}/guests')).json()
    assert next(g for g in listed if g['id']==gid)['gender'] is None
    stats=(await ctx.client.get(f'/api/events/{eid}/dashboard/demographics')).json()
    assert stats['confirmed']['not_provided']==1
    async with _Session() as db:
        g=await db.get(Guest,gid)
        assert (g.first_name,g.last_name,g.phone,g.qr_token,g.rsvp_status)==before
        audits=(await db.scalars(select(GuestProfileAudit).where(GuestProfileAudit.guest_id==gid))).all()
        assert len(audits)==2 and all(a.actor_user_id==ctx.ids['user_a'].id for a in audits)
        assert (await db.scalar(select(RSVPAnswer).where(RSVPAnswer.guest_id==gid))).answer=='Female'

@pytest.mark.asyncio
async def test_gender_patch_validation_event_isolation_and_authorization(ctx):
    eid=ctx.ids['event_a']
    async with _Session() as db:gid=await db.scalar(select(Guest.id).where(Guest.event_id==eid))
    ctx.login(ctx.ids['user_a'])
    assert (await ctx.client.patch(f'/api/events/{eid}/guests/{gid}',json={'gender':'guessed'})).status_code==422
    ctx.login(ctx.ids['user_b'])
    assert (await ctx.client.patch(f'/api/events/{eid}/guests/{gid}',json={'gender':'Female'})).status_code in (403,404)
