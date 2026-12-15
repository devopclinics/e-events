import pytest
from sqlalchemy import select
from conftest import _Session
from app.models import Guest, GuestIdentityAlias
from app.services.guest_identity import token_hash, source_key, guest_token_matches, imported_guest_alias, remember_source_identity
from app.routers.guests import _process_csv

@pytest.mark.asyncio
async def test_retired_links_resolve_only_to_kept_guest(ctx):
    async with _Session() as db:
        keep=Guest(event_id=ctx.ids['event_a'],first_name='Sakeenah',last_name='Raji',phone='+18328518243',qr_token='kept-qr',invite_token='kept-invite',rsvp_status='confirmed')
        db.add(keep);await db.flush()
        db.add(GuestIdentityAlias(retired_guest_id='retired',guest_id=keep.id,event_id=keep.event_id,source_key=source_key('Sakinah','Raji',keep.phone),invite_hash=token_hash('old-invite'),qr_hash=token_hash('old-qr')))
        await db.flush()
        for kind,token in [('invite_token','old-invite'),('qr_token','old-qr'),('qr_token','kept-qr')]:
            assert (await db.scalar(select(Guest).where(guest_token_matches(kind,token)))).id==keep.id
        assert await db.scalar(select(Guest).where(guest_token_matches('qr_token','unknown'))) is None
        assert await imported_guest_alias(db,'other-event','Sakinah','Raji',keep.phone) is None
        assert await imported_guest_alias(db,keep.event_id,'Different','Person',keep.phone) is None
        assert await imported_guest_alias(db,keep.event_id,'Sakinah','Raji','+15551230000') is None
        result=await _process_csv('first_name,last_name,phone\nSakinah,Raji,+18328518243\n',keep.event_id,db)
        assert result['added']==0
        assert keep.first_name=='Sakeenah' and keep.rsvp_status=='confirmed'

@pytest.mark.asyncio
async def test_new_registration_name_correction_remains_syncable(ctx):
    async with _Session() as db:
        g=Guest(event_id=ctx.ids['event_a'],first_name='Original',last_name='Name',phone='+18327941707',qr_token='name-change')
        db.add(g);await db.flush()
        await remember_source_identity(db,g);await db.flush()
        await remember_source_identity(db,g);await db.flush()
        g.first_name='Corrected';await db.flush()
        result=await _process_csv('first_name,last_name,phone\nOriginal,Name,+18327941707\n',g.event_id,db)
        assert result['added']==0
        aliases=(await db.execute(select(GuestIdentityAlias).where(GuestIdentityAlias.guest_id==g.id))).scalars().all()
        assert len(aliases)==1

@pytest.mark.asyncio
async def test_shared_phone_without_approved_alias_stays_separate(ctx):
    async with _Session() as db:
        result=await _process_csv('first_name,last_name,phone\nFirst,Person,+18327941707\nSecond,Person,+18327941707\n',ctx.ids['event_a'],db)
        assert result['added']==2

@pytest.mark.asyncio
async def test_old_personal_link_loads_existing_registration(ctx):
    from app.models import Event
    async with _Session() as db:
        event=await db.get(Event,ctx.ids['event_a']);event.status='active';event.invite_mode='closed';event.rsvp_enabled=True
        keep=Guest(event_id=event.id,first_name='Registered',last_name='Person',phone='+18327941707',invite_token='canonical-link',qr_token='canonical-pass',rsvp_status='confirmed')
        db.add(keep);await db.flush()
        db.add(GuestIdentityAlias(retired_guest_id='retired-http',guest_id=keep.id,event_id=event.id,invite_hash=token_hash('retired-link'),qr_hash=token_hash('retired-pass')))
        await db.commit()
    old=await ctx.client.get('/api/invite/token/retired-link')
    canonical=await ctx.client.get('/api/invite/token/canonical-link')
    assert old.status_code==canonical.status_code==200,(old.text,canonical.text)
    assert old.json()==canonical.json()
