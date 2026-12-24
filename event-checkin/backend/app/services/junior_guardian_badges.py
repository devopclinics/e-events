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

USAGE_NOTICE='JUNIOR PLATFORM CHECK-IN ONLY'
REGULAR_PLATFORM_NOTICE='Not for regular Platform check-in. Use your regular Platform pass for that.'

def sms_body(links):
 return 'Festio: '+USAGE_NOTICE+'.\n'+REGULAR_PLATFORM_NOTICE+'\nKeep these links private.\n'+'\n'.join(links)+'\nEach child has a separate badge. Staff pickup checks still apply.'

def digest(value):return hashlib.sha256(json.dumps(value,sort_keys=True).encode()).hexdigest()
async def audience(event,db,channel="email"):
 from .junior_broadcasts import phone
 if not (event.setup_preferences or {}).get("junior_guardian_badges_enabled",True):return {},[{"name":"Guardian QR sharing","reason":"QR badge sharing is disabled in JP Settings"}]
 children=(await db.scalars(select(JuniorChild).where(JuniorChild.event_id==event.id,JuniorChild.retired_at.is_(None)).order_by(JuniorChild.id))).all()
 contacts=(await db.scalars(select(JuniorContact).where(JuniorContact.child_id.in_([c.id for c in children])).order_by(JuniorContact.id))).all() if children else []
 guests={g.id:g for g in (await db.scalars(select(Guest).where(Guest.event_id==event.id))).all()};groups={};skips=[]
 def destination(c):
  g=guests.get(c.guardian_guest_id)
  return (phone(c.phone),phone(g.phone) if g else None) if channel=='sms' else ((c.email or '').strip().lower(),(g.email or '').strip().lower() if g else None)
 blocked_pairs={(c.guardian_guest_id,c.child_id) for c in contacts if not c.notify or not all(destination(c)) or destination(c)[0]!=destination(c)[1] or (channel=='sms' and (not c.sms_consent or not getattr(guests.get(c.guardian_guest_id),'sms_consent',False)))}
 for child in children:
  child_guest=guests.get(child.guest_id);valid=False
  for c in [x for x in contacts if x.child_id==child.id]:
   guardian=guests.get(c.guardian_guest_id);reason=None
   if not child_guest or not shared.is_junior(event,child_guest) or not child_guest.qr_token or child_guest.rsvp_status=='declined':reason='Child badge is unavailable'
   elif not guardian or shared.is_junior(event,guardian):reason='Guardian link needs review'
   elif not c.notify:reason='Guardian '+channel+' permission is not recorded'
   elif (c.guardian_guest_id,c.child_id) in blocked_pairs:reason='Conflicting guardian permissions or contact links need review'
   elif channel=='sms' and not (c.sms_consent and guardian.sms_consent):reason='Guardian SMS permission is not recorded'
   elif not all(destination(c)) or destination(c)[0]!=destination(c)[1]:reason='Guardian '+channel+' is missing or conflicts with Guest List'
   if not reason and channel=='email':
    try:TypeAdapter(EmailStr).validate_python(guardian.email.strip())
    except ValueError:reason='Guardian email is invalid'
   if reason:skips.append({'child':child.name,'name':c.name,'reason':reason});continue
   valid=True;g=groups.setdefault(guardian.id,{'id':guardian.id,'name':shared.person_name(guardian),'email':(guardian.email or '').strip().lower(),'phone':phone(guardian.phone),'children':[],'badges':[],'verified':True,'notify':True,'sms':bool(guardian.sms_consent),'whatsapp':False})
   if child.id not in {b['id'] for b in g['badges']}:
    g['children'].append(shared.person_name(child_guest));g['badges'].append({'id':child.id,'guest_id':child_guest.id,'name':shared.person_name(child_guest),'proof':digest([child_guest.qr_token,c.id,c.relationship,c.notify,*([c.sms_consent,guardian.sms_consent,phone(guardian.phone)] if channel=='sms' else [])])})
  if not valid and not any(x['child']==child.name for x in skips):skips.append({'child':child.name,'name':'Unlinked child','reason':'No ready guardian link'})
 addresses={}
 for g in groups.values():addresses.setdefault(g['phone'] if channel=='sms' else g['email'],[]).append(g['id'])
 for email,ids in addresses.items():
  if len(ids)>1:
   for gid in ids:
    g=groups.pop(gid);skips.append({'name':g['name'],'child':', '.join(g['children']),'reason':('Phone' if channel=='sms' else 'Email')+' shared by separate guardian identities; review before sharing badges'})
 for g in groups.values():
  g['badges'].sort(key=lambda b:b['id']);g['children']=sorted(g['children']);g['proof']=digest({k:g[k] for k in ('id','name','email','badges',*(['phone'] if channel=='sms' else []))})
 skips.sort(key=lambda s:(s.get('name',''),s.get('child',''),s['reason']))
 return groups,skips

async def transport(row):
 from . import junior_broadcasts as broadcasts
 async with AsyncSessionLocal() as db:
  event=await db.get(Event,row.event_id);people,_=await audience(event,db,row.channel);person=people.get(row.context['target_ids'][0])
  if not person or person['proof']!=row.context.get('badge_proof'):return {'accepted':False}
  if row.channel=='sms':
   from services import messaging
   links=[]
   for badge in person['badges']:
    guest=await db.get(Guest,badge['guest_id'])
    links.append(badge['name']+': https://festio.events/scan/'+guest.qr_token)
   body=sms_body(links)
   context=messaging._event_context.set(event.id)
   from .junior_notification_policy import guardian_sms_footer
   try:result=await messaging.send_custom_sms(phone=person['phone'],body=body,include_footer=guardian_sms_footer(event))
   finally:messaging._event_context.reset(context)
   result=result if isinstance(result,dict) else {}
   return {'accepted':bool(result.get('provider_message_id')) and str(result.get('status','')).lower() not in ('failed','undelivered','error','rejected'),'provider_id':result.get('provider_message_id'),'provider':result.get('provider')}
  import qrcode
  images=[];attachments=[];cards=''
  for index,badge in enumerate(person['badges'],1):
   guest=await db.get(Guest,badge['guest_id']);image=io.BytesIO();qrcode.make(guest.qr_token).save(image,format='PNG');content=image.getvalue();cid='ward-'+badge['id'];filename='festio-'+(re.sub(r'[^a-zA-Z0-9]+','-',badge['name']).strip('-')[:60] or 'child')+'-badge-'+str(index)+'.png';images.append((filename,content,cid));attachments.append((filename,content,'image/png'))
   cards+='<section style="border:1px solid #e4ddcf;border-radius:10px;padding:16px;margin:14px 0"><h3>'+escape(badge['name'])+'</h3><img width="180" height="180" alt="Child identification QR" src="cid:'+cid+'"></section>'
  html=email_content(event,person,cards)
  accepted=await send_simple_email(person['email'],row.subject,html,event_id=event.id,message_kind='jp-broadcast:'+row.id,inline_images=images,attachments=attachments)
  return {'accepted':bool(accepted)}


def email_content(event,person,cards):
 return '<html><body style="background:#faf6ee;font-family:Arial;color:#211a13"><div style="max-width:600px;margin:24px auto;background:#fffdf9;padding:28px;border-radius:14px"><h2 style="color:#174f40">Festio Juniors</h2><h1 style="font-size:24px">Your children’s QR badges</h1><p>'+escape(event.name)+'</p><div style="background:#fff3d6;border:1px solid #d3b16a;border-radius:8px;padding:14px;margin:16px 0"><strong>'+escape(USAGE_NOTICE)+'</strong><br>'+escape(REGULAR_PLATFORM_NOTICE)+'</div><p>Hello '+escape(person['name'])+',</p><p>These QR badges belong to the children linked to you below. Each child has a separate, named badge. Show the correct child’s badge at Junior Platform check-in. Keep this email private.</p>'+cards+'<p>A QR identifies a child. Staff still verify the authorized adult and complete the required drop-off, screening and pickup checks.</p></div></body></html>'


def sample(event,names=None,guardian='Sample guardian'):
 """Same badge layout, with unmistakably invalid QR payloads and no child tokens."""
 import base64,qrcode
 images=[];cards=''
 for index,name in enumerate(names or ['Sample child','Sample sibling'],1):
  output=io.BytesIO();qrcode.make('FESTIO-JP-SAMPLE-NOT-A-VALID-BADGE').save(output,format='PNG')
  content=output.getvalue();src='data:image/png;base64,'+base64.b64encode(content).decode()
  cards+='<section style="border:1px solid #e4ddcf;border-radius:10px;padding:16px;margin:14px 0"><h3>'+escape(name)+'</h3><img width="180" height="180" alt="Sample QR — not valid for check-in" src="'+src+'"><p style="color:#965225">SAMPLE ONLY · Not valid for check-in or pickup</p></section>'
  images.append(('sample-child-'+str(index)+'.png',content,'image/png'))
 return email_content(event,{'name':guardian},cards),images
