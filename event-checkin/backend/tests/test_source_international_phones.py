from unittest.mock import AsyncMock
import pytest
from sqlalchemy import select,func
from conftest import _Session
from app.models import Event,Guest
from app.routers import guests

@pytest.mark.asyncio
async def test_explicit_source_format_handles_numeric_country_codes_without_messages(ctx,monkeypatch):
    csv=b'first_name,last_name,phone,email,gender\nFirst,Invitee,13466298486,,Male\nFarouq,Faleti,2347040234158,,Male\nFirst,Invitee,13466298486,,Male\n'
    fetch=AsyncMock(return_value=(csv,'sheet.csv'))
    monkeypatch.setattr(guests,'_fetch_sheet_csv',fetch)
    async with _Session() as db:
        e=await db.get(Event,ctx.ids['event_a']);e.invite_mode='closed';e.setup_preferences={'source_phone_country_codes_included':True}
        await db.commit()
        result=await guests.import_from_source_url('https://example.com/sheet',e.id,db)
        assert result['added']==2 and result['skipped']==1
        imported=(await db.scalars(select(Guest).where(Guest.event_id==e.id,Guest.last_name.in_(['Invitee','Faleti'])))).all()
        assert {g.phone for g in imported}=={'+13466298486','+2347040234158'}
        assert all(g.email is None and g.rsvp_status=='invited' and g.qr_generated_at is None for g in imported)
        again=await guests.import_from_source_url('https://example.com/sheet',e.id,db)
        assert again['added']==0 and again['skipped']==3
        assert await db.scalar(select(func.count()).where(Guest.event_id==e.id,Guest.rsvp_status=='confirmed'))==0
    # Local-number validation elsewhere still rejects a stray extra digit.
    assert guests._normalize_phone('83279417070') is None
