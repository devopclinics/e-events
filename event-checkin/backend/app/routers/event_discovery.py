"""Explicitly published free event listings; never enables checkout or RSVP."""
import re
from datetime import datetime
from fastapi import APIRouter,Depends,Response
from sqlalchemy import select,func
from ..database import get_db
from ..models import Event,Organization
router=APIRouter()
@router.get('/events')
async def listings(response:Response,db=Depends(get_db)):
    now=datetime.utcnow()
    rows=(await db.execute(select(Event,Organization).join(Organization,Organization.id==Event.org_id).where(Event.status=='active',Event.rsvp_enabled.is_(True),Event.setup_preferences['public_discovery']['enabled'].as_boolean().is_(True),func.coalesce(Event.event_end_date,Event.event_date)>=now).order_by(Event.event_date).limit(250))).all()
    events=[]
    for e,org in rows:
        cfg=(e.setup_preferences or {}).get('public_discovery') or {};slug=cfg.get('site_slug','')
        if not isinstance(slug,str) or not re.fullmatch(r'[a-z0-9]+(?:-[a-z0-9]+)*',slug):continue
        events.append({'id':e.id,'name':e.name,'description':e.description,'event_type':e.event_type,'organizer_name':cfg.get('organizer_name') or org.name,'organizer_slug':org.slug,'event_date':e.event_date,'event_end_date':e.event_end_date,'timezone':e.timezone,'venue_name':e.venue_name,'venue_address':e.venue_address,'cover_image':cfg.get('cover_image') or e.invite_cover_image,'currency':'USD','from_price':0,'price_label':'Free','price_caption':'Invitation-only registration' if e.invite_mode=='closed' else 'Registration required','registration_mode':'invitation_only' if e.invite_mode=='closed' else 'registration','sales_url':'/site/'+slug,'timing':'current' if e.event_date<=now else 'upcoming'})
    response.headers['Cache-Control']='no-store'
    return {'events':events}
