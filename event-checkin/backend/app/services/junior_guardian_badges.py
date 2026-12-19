"""Reviewed guardian-specific QR mail. No action credentials in stored snapshots."""
import hashlib,io,json,re
from html import escape
from sqlalchemy import select
from pydantic import TypeAdapter,EmailStr
from fastapi import HTTPException
from ..models import Guest,Event
from ..junior_models import JuniorChild,JuniorContact
from ..database import AsyncSessionLocal
from . import junior_guests as shared
from services.email_service import send_simple_email

def digest(value):return hashlib.sha256(json.dumps(value,sort_keys=True).encode()).hexdigest()
async def audience(event,db):
 children=(await db.scalars(select(JuniorChild).where(JuniorChild.event_id==event.id,JuniorChild.retired_at.is_(None)).order_by(JuniorChild.id))).all()
 contacts=(await db.scalars(select(JuniorContact).where(JuniorContact.child_id.in_([c.id for c in children])).order_by(JuniorContact.id))).all() if children else []
 guests={g.id:g for g in (await db.scalars(select(Guest).where(Guest.event_id==event.id))).all()};groups={};skips=[]
 blocked_pairs={(c.guardian_guest_id,c.child_id) for c in contacts if not c.notify or not c.email or not guests.get(c.guardian_guest_id) or not guests[c.guardian_guest_id].email or c.email.strip().lower()!=guests[c.guardian_guest_id].email.strip().lower()}
 for child in children:
  child_guest=guests.get(child.guest_id);valid=False
  for c in [x for x in contacts if x.child_id==child.id]:
   guardian=guests.get(c.guardian_guest_id);reason=None
   if not child_guest or not shared.is_junior(event,child_guest) or not child_guest.qr_token:reason='Child badge is unavailable'
   elif not guardian or shared.is_junior(event,guardian):reason='Guardian link needs review'
   elif not c.notify:reason='Guardian email permission is not recorded'
   elif (c.guardian_guest_id,c.child_id) in blocked_pairs:reason='Conflicting guardian permissions or contact links need review'
   elif not guardian.email or not c.email or guardian.email.strip().lower()!=c.email.strip().lower():reason='Guardian email is missing or conflicts with Guest List'
   if not reason:
    try:TypeAdapter(EmailStr).validate_python(guardian.email.strip())
    except ValueError:reason='Guardian email is invalid'
   if reason:skips.append({'child':child.name,'name':c.name,'reason':reason});continue
   valid=True;g=groups.setdefault(guardian.id,{'id':guardian.id,'name':shared.person_name(guardian),'email':guardian.email.strip().lower(),'phone':None,'children':[],'badges':[],'verified':True,'notify':True,'sms':False,'whatsapp':False})
   if child.id not in {b['id'] for b in g['badges']}:
    g['children'].append(shared.person_name(child_guest));g['badges'].append({'id':child.id,'guest_id':child_guest.id,'name':shared.person_name(child_guest),'proof':digest([child_guest.qr_token,c.id,c.relationship,c.notify])})
  if not valid and not any(x['child']==child.name for x in skips):skips.append({'child':child.name,'name':'Unlinked child','reason':'No ready guardian link'})
 addresses={}
 for g in groups.values():addresses.setdefault(g['email'],[]).append(g['id'])
 for email,ids in addresses.items():
  if len(ids)>1:
   for gid in ids:
    g=groups.pop(gid);skips.append({'name':g['name'],'child':', '.join(g['children']),'reason':'Email shared by separate guardian identities; review before sharing badges'})
 for g in groups.values():
  g['badges'].sort(key=lambda b:b['id']);g['children']=sorted(g['children']);g['proof']=digest({k:g[k] for k in ('id','name','email','badges')})
 skips.sort(key=lambda s:(s.get('name',''),s.get('child',''),s['reason']))
 return groups,skips

async def transport(row):
 from . import junior_broadcasts as broadcasts
 async with AsyncSessionLocal() as db:
  event=await db.get(Event,row.event_id);people,_=await audience(event,db);person=people.get(row.context['target_ids'][0])
  if not person or person['proof']!=row.context.get('badge_proof'):return {'accepted':False}
  import qrcode
  images=[];attachments=[];cards=''
  for index,badge in enumerate(person['badges'],1):
   guest=await db.get(Guest,badge['guest_id']);image=io.BytesIO();qrcode.make(guest.qr_token).save(image,format='PNG');content=image.getvalue();cid='ward-'+badge['id'];filename='festio-'+(re.sub(r'[^a-zA-Z0-9]+','-',badge['name']).strip('-')[:60] or 'child')+'-badge-'+str(index)+'.png';images.append((filename,content,cid));attachments.append((filename,content,'image/png'))
   cards+='<section style="border:1px solid #e4ddcf;border-radius:10px;padding:16px;margin:14px 0"><h3>'+escape(badge['name'])+'</h3><img width="180" height="180" alt="Child identification QR" src="cid:'+cid+'"></section>'
  html='<html><body style="background:#faf6ee;font-family:Arial;color:#211a13"><div style="max-width:600px;margin:24px auto;background:#fffdf9;padding:28px;border-radius:14px"><h2 style="color:#174f40">Festio Juniors</h2><h1 style="font-size:24px">Your children’s QR badges</h1><p>'+escape(event.name)+'</p><p>Hello '+escape(person['name'])+',</p><p>These QR badges belong to the children linked to you below. Keep this email private and have the relevant badge ready when staff request it.</p>'+cards+'<p>A QR identifies a child. Staff still verify the authorized adult and complete the required drop-off, screening and pickup checks.</p></div></body></html>'
  accepted=await send_simple_email(person['email'],row.subject,html,event_id=event.id,message_kind='jp-broadcast:'+row.id,inline_images=images,attachments=attachments)
  return {'accepted':bool(accepted)}
