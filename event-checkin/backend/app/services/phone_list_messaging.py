"""Main Communications access for phone-list messages, independent of Juniors."""
from fastapi import HTTPException
from sqlalchemy import select
from ..models import Event,EventUser
from ..auth import _org_role

async def access(event_id,actor,db,write=False):
 event=await db.scalar(select(Event).where(Event.id==event_id).with_for_update()) if write else await db.get(Event,event_id)
 if not event:raise HTTPException(404,'Event not found')
 if actor.is_platform_superadmin:return event,None,None,True
 role=await _org_role(actor,event.org_id,db)
 if not role:raise HTTPException(404,'Event not found')
 if role in ('owner','admin'):return event,None,None,True
 eu=await db.scalar(select(EventUser).where(EventUser.event_id==event_id,EventUser.user_id==actor.id))
 if not eu or eu.guest_service_scoped:raise HTTPException(403,'Messaging access required')
 level=(eu.feature_permissions or {}).get('messages')
 if eu.feature_permissions is not None and (level not in ('view','manage') or (write and level!='manage')):raise HTTPException(403,'Messaging access required')
 if eu.event_role!='manager' and level not in ('view','manage'):raise HTTPException(403,'Messaging access required')
 if write and eu.access_level=='view':raise HTTPException(403,'This event access is view-only')
 return event,None,None,False
