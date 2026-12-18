from datetime import datetime,timedelta
import pytest
from conftest import _Session
from app.models import Event
async def publish(ctx,**kw):
 async with _Session() as db:
  e=await db.get(Event,ctx.ids['event_a']);e.status='active';e.rsvp_enabled=True;e.invite_mode='closed';e.event_date=datetime.utcnow()+timedelta(days=10);e.event_end_date=e.event_date+timedelta(hours=8);e.setup_preferences={'public_discovery':{'enabled':True,'site_slug':'readiness-lab','organizer_name':'Masjid-ul-Mumineen'}}
  for k,v in kw.items():setattr(e,k,v)
  await db.commit()
@pytest.mark.asyncio
async def test_listing_opt_in_only_public_facts_and_no_registration_change(ctx):
 assert (await ctx.client.get('/api/discovery/events')).json()=={'events':[]}
 await publish(ctx)
 r=await ctx.client.get('/api/discovery/events');assert r.status_code==200 and r.headers['cache-control']=='no-store';rows=r.json()['events'];assert len(rows)==1;item=rows[0];assert item['sales_url']=='/site/readiness-lab' and item['price_label']=='Free' and item['registration_mode']=='invitation_only'
 assert not {'rsvp_token','invite_token','setup_preferences','guest_count','review_link','speaker_token'}&set(item)
 async with _Session() as db:e=await db.get(Event,ctx.ids['event_a']);assert e.invite_mode=='closed'
@pytest.mark.asyncio
@pytest.mark.parametrize('change',[{'status':'draft'},{'rsvp_enabled':False},{'event_end_date':datetime.utcnow()-timedelta(days=1)},{'setup_preferences':{'public_discovery':{'enabled':True,'site_slug':'https://evil.example'}}},{'setup_preferences':{'public_discovery':{'enabled':False,'site_slug':'readiness-lab'}}}])
async def test_hidden_expired_and_invalid_destinations_not_listed(ctx,change):
 await publish(ctx,**change);assert (await ctx.client.get('/api/discovery/events')).json()['events']==[]
